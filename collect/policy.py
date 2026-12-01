"""Policy record: comment letters and congressional testimony by member firms and their people.

1. SEC comment letters (no key needed): every SEC rulemaking with a comment file in the window, commenter lists
   scraped from sec.gov/rules-regulations/public-comments/<file>. Commenter names matched to members.
2. regulations.gov comments to other agencies (Treasury, Commerce, FTC, USPTO, FDA, CMS, DOE...) and
   3. congressional hearing witnesses (congress.gov API): both need a free api.data.gov key in the environment
   variable DATA_GOV_KEY (https://api.data.gov/signup/). Without it those parts are skipped and the run says so.

Writes data/raw/policy_items.jsonl. Usage: python3 collect/policy.py START END
"""
import html, json, os, re, sys, urllib.parse
from datetime import date
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, extract, get, item_id, load_jsonl, members, to_date, write_jsonl

OUT = os.path.join(RAW, "policy_items.jsonl")
TEXTS = os.path.join(DATA, "texts")
SEC_UA = {"User-Agent": "research-script contact@example.com"}
KEY = os.environ.get("DATA_GOV_KEY", "")
STOP = re.compile(r"\b(ventures?|capital|partners|management|vc|fund|llc|lp|inc|the|group|investments?)\b", re.I)


def matcher():
    """Firm-name patterns: full name, plus a distinctive core when it is long enough to be safe."""
    import csv
    aliases = {}
    for a in csv.DictReader(open(os.path.join(os.path.dirname(DATA), "config", "aliases.csv"))):
        aliases.setdefault(a["firm"], set()).add(a["alias"])
    pats = []
    for m in members():
        name = re.sub(r"\s*\(.*?\)", "", m["firm"]).strip()
        alts = {name} | aliases.get(m["firm"], set())
        pats.append((m["firm"], re.compile(r"\b(" + "|".join(re.escape(a) for a in alts) + r")\b", re.I)))
    return pats


def _excl():
    import csv
    p = os.path.join(os.path.dirname(DATA), "config", "exclude.csv")
    return [(r["firm"], r["match"].lower()) for r in csv.DictReader(open(p))] if os.path.exists(p) else []


EXCL = _excl()


def match_firms(text, pats):
    t = text.lower()
    return [f for f, rx in pats if rx.search(text) and not any(f == ef and em in t for ef, em in EXCL)]


def sec_files(ws, we):
    files = {}
    for page in range(0, 8):
        _, h = get(f"https://www.sec.gov/rules-regulations/rulemaking-activity?page={page}", headers=SEC_UA, min_gap=0.5)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
        oldest = None
        for r in rows:
            m = re.search(r"href=\"(/rules-regulations/(\d{4})/(\d\d)/(s7-[\w-]+)[^\"]*)\"", r, re.I)
            if not m:
                continue
            d = date(int(m.group(2)), int(m.group(3)), 1)
            oldest = d if not oldest or d < oldest else oldest
            title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", r))).strip()
            if d >= date(ws.year - 1, ws.month, 1):  # comment periods can run past the release month
                files.setdefault(m.group(4).lower(), {"file": m.group(4).lower(), "title": title[:200], "release": str(d), "link": "https://www.sec.gov" + m.group(1)})
        if oldest and oldest < date(ws.year - 1, ws.month, 1):
            break
    return list(files.values())


def sec_comments(f, ws, we, max_pages=250):
    out = []
    for page in range(max_pages):
        url = f"https://www.sec.gov/rules-regulations/public-comments/{f['file']}?page={page}"
        try:
            _, h = get(url, headers=SEC_UA, min_gap=0.5)
        except Exception:
            break
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
        got = 0
        for r in rows:
            link = re.search(r'href="(/comments/[^"]+\.(?:pdf|htm|html))"', r)
            cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
            if not link or len(cells) < 3:
                continue
            got += 1
            d = to_date(cells[0].replace(".", "").replace("Sept", "Sep"))
            out.append({"date": d, "type": cells[1], "name": cells[-1], "url": "https://www.sec.gov" + link.group(1)})
        if not got:
            break
    return [c for c in out if c["date"] and ws <= c["date"] <= we]


def letter_text(url):
    try:
        _, body = get(url, headers=SEC_UA, binary=url.endswith(".pdf"), min_gap=0.5, timeout=60)
    except Exception:
        return ""
    if url.endswith(".pdf"):
        import io
        try:
            from pypdf import PdfReader
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(body)).pages[:40])
        except Exception:
            return ""
    return extract(body, url)["text"] or re.sub(r"<[^>]+>", " ", body)


def regs_gov(ws, we, pats):
    """Comments on any federal docket whose submitter organization matches a member (needs DATA_GOV_KEY)."""
    out = []
    for firm, rx in pats:
        name = re.sub(r"\s*\(.*?\)", "", firm)
        print("regs.gov", firm, len(out), flush=True) if pats.index((firm, rx)) % 50 == 0 else None
        q = urllib.parse.urlencode({"filter[searchTerm]": f'"{name}"', "filter[postedDate][ge]": str(ws), "filter[postedDate][le]": str(we), "page[size]": 50, "api_key": KEY})
        try:
            _, body = get("https://api.regulations.gov/v4/comments?" + q, min_gap=4.0)
        except Exception as e:
            print("regs.gov", firm, e, flush=True)
            continue
        for c in json.loads(body).get("data", []):
            a = c.get("attributes", {})
            title = a.get("title", "")
            if not rx.search(title):
                continue  # only letters submitted by/for the firm, not ones that merely mention it
            out.append({"firm": firm, "date": to_date(a.get("postedDate")), "name": title, "url": f"https://www.regulations.gov/comment/{c['id']}",
                        "agency": a.get("agencyId", ""), "docket": a.get("docketId", ""), "type": "regulations.gov comment"})
    return out


def hearings(ws, we, pats):
    """Congressional hearing witnesses (congress.gov API, needs DATA_GOV_KEY)."""
    out = []
    for chamber in ("house", "senate"):
        offset = 0
        while offset < 3000:
            q = urllib.parse.urlencode({"api_key": KEY, "format": "json", "limit": 250, "offset": offset})
            try:
                _, body = get(f"https://api.congress.gov/v3/committee-meeting/119/{chamber}?{q}", min_gap=1.0)
            except Exception as e:
                print("congress", e, flush=True)
                break
            ms = json.loads(body).get("committeeMeetings", [])
            if not ms:
                break
            from concurrent.futures import ThreadPoolExecutor

            def detail(m):
                try:
                    _, b2 = get(m["url"] + ("&" if "?" in m["url"] else "?") + f"api_key={KEY}&format=json", min_gap=1.0, lane=str(hash(m["url"]) % 3))
                    return json.loads(b2).get("committeeMeeting", {})
                except Exception:
                    return None
            with ThreadPoolExecutor(3) as ex:
                details = [x for x in ex.map(detail, ms) if x]
            print(f"{chamber} meetings {offset}+{len(ms)}: {len(out)} member witnesses so far", flush=True)
            for mt in details:
                d = to_date(mt.get("date"))
                if not d or not (ws <= d <= we):
                    continue
                for w in mt.get("witnesses", []):
                    blob = f"{w.get('name','')} {w.get('position','')} {w.get('organization','')}"
                    for firm in match_firms(blob, pats):
                        docs = [x.get("url") for x in mt.get("witnessDocuments", []) if w.get("name", "").split()[-1] in (x.get("url") or "")]
                        out.append({"firm": firm, "date": d, "name": blob.strip(), "title": mt.get("title", ""), "url": (docs[0] if docs else f"https://www.congress.gov/event/119th-congress/{chamber}-event/{mt.get('eventId')}"),
                                    "type": "congressional testimony", "committee": ", ".join(c.get("name", "") for c in mt.get("committees", []))})
            offset += 250
    return out


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    pats = matcher()
    if "--federal-only" in sys.argv:
        out2 = os.path.join(RAW, "policy_federal_items.jsonl")
        rows = {r["id"]: r for r in load_jsonl(out2)}
        part = sys.argv[sys.argv.index("--federal-only") + 1] if len(sys.argv) > sys.argv.index("--federal-only") + 1 else "both"
        out2 = os.path.join(RAW, f"policy_federal_{part}_items.jsonl")
        rows = {r["id"]: r for r in load_jsonl(out2)}
        found = (regs_gov(ws, we, pats) if part in ("regs", "both") else []) + (hearings(ws, we, pats) if part in ("hearings", "both") else [])
        for c in found:
            iid = item_id(c["url"] + c["firm"])
            rows.setdefault(iid, {"id": iid, "firm": c["firm"], "channel": "policy", "subtype": c["type"], "url": c["url"], "date": str(c["date"]),
                                  "title": c.get("title") or c["name"], "author": c["name"], "outlet": c.get("agency") or c.get("committee", ""), "words": 0,
                                  "docket": c.get("docket", "")})
            write_jsonl(out2, rows.values())
        print("federal policy items:", len(rows))
        return
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    files = sec_files(ws, we)
    print(f"SEC comment files to scan: {len(files)}", flush=True)
    for f in files:
        cs = sec_comments(f, ws, we)
        hits = 0
        for c in cs:
            for firm in match_firms(c["name"], pats):
                iid = item_id(c["url"])
                if iid in rows:
                    continue
                text = letter_text(c["url"])
                open(os.path.join(TEXTS, iid + ".txt"), "w").write(text)
                sub = "SEC meeting memo" if c["name"].lower().startswith("memorandum") else "SEC comment letter"
                rows[iid] = {"id": iid, "firm": firm, "channel": "policy", "subtype": sub, "needs_confirm": True, "url": c["url"], "date": str(c["date"]),
                             "title": f"Comment on {f['file'].upper()}: {f['title'][:140]}", "author": c["name"], "outlet": "SEC", "words": len(text.split())}
                hits += 1
        print(f"{f['file']}: {len(cs)} comments in window, {hits} member letters", flush=True)
    if KEY and "--sec-only" not in sys.argv:
        part = sys.argv[sys.argv.index("--federal-only") + 1] if len(sys.argv) > sys.argv.index("--federal-only") + 1 else "both"
        out2 = os.path.join(RAW, f"policy_federal_{part}_items.jsonl")
        rows = {r["id"]: r for r in load_jsonl(out2)}
        found = (regs_gov(ws, we, pats) if part in ("regs", "both") else []) + (hearings(ws, we, pats) if part in ("hearings", "both") else [])
        for c in found:
            iid = item_id(c["url"] + c["firm"])
            rows.setdefault(iid, {"id": iid, "firm": c["firm"], "channel": "policy", "subtype": c["type"], "url": c["url"], "date": str(c["date"]),
                                  "title": c.get("title") or c["name"], "author": c["name"], "outlet": c.get("agency") or c.get("committee", ""), "words": 0})
    else:
        print("DATA_GOV_KEY not set: skipped regulations.gov comments and congressional hearings.", flush=True)
    write_jsonl(OUT, rows.values())
    print(f"policy items: {len(rows)}")


if __name__ == "__main__":
    main()
