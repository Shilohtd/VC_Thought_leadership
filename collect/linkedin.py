"""Collect posts from member firms' LinkedIn company pages through Bright Data's LinkedIn posts scraper.

LinkedIn needs a login, so the other collectors can't reach it. Bright Data's Scraper API reads the
public company feed and returns one record per post (dataset gd_lyy3tktm25m4avu764, discover by company URL).
Records are billed per post; the free tier covers 5,000 a month, so keep pages x PER_PAGE under that.

Pages come from config/linkedin_pages.csv (firm, linkedin_url, note, per_page). Rows with no linkedin_url are skipped.
`firm` must match a name in data/members.csv. per_page, when filled, replaces --per-page for that firm: use it
for pages that post more than 30 times a month.

Usage:
    BRIGHTDATA_API_KEY=... python3 collect/linkedin.py [--per-page 30] [--only "<firm>" ...]
    python3 collect/linkedin.py --from-file snapshot.json     (a snapshot already downloaded as JSON)

Writes data/raw/linkedin_items.jsonl (merged with what is already there, keyed by post) and data/texts/<id>.txt,
which classify.py picks up as channel "linkedin". The API key is read from the environment only; never commit it.
"""
import argparse, csv, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, ROOT, SINCE, item_id, load_jsonl, members, to_date, write_jsonl

API = "https://api.brightdata.com/datasets/v3"
DATASET = "gd_lyy3tktm25m4avu764"
TEXTS = os.path.join(DATA, "texts")
OUT = os.path.join(RAW, "linkedin_items.jsonl")
PAGES = os.path.join(ROOT, "config", "linkedin_pages.csv")
CAPS = {}  # page url -> its own per_page


def pages(only=None):
    names = {m["firm"] for m in members()}
    out = {}
    for r in csv.DictReader(open(PAGES, newline="", encoding="utf-8-sig")):
        u = (r.get("linkedin_url") or "").strip().rstrip("/")
        if not u or (only and r["firm"] not in only):
            continue
        if r["firm"] not in names:
            print("  not a member name, skipped:", r["firm"])
            continue
        out[u.lower()] = r["firm"]
        if (r.get("per_page") or "").strip().isdigit():
            CAPS[u.lower()] = int(r["per_page"])
    return out


def call(path, key, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.status, r.read().decode("utf-8", "ignore")


def fetch(urls, key, per_page):
    _, body = call(f"/trigger?dataset_id={DATASET}&include_errors=true&type=discover_new&discover_by=company_url&limit_per_input={per_page}",
                   key, [{"url": u} for u in urls])
    sid = json.loads(body)["snapshot_id"]
    print("snapshot", sid, "for", len(urls), "pages; this takes 15 to 25 minutes")
    while True:
        time.sleep(30)
        st = json.loads(call("/progress/" + sid, key)[1])
        if st.get("status") not in ("starting", "running", "building"):
            break
    if st.get("status") != "ready":
        sys.exit(f"snapshot {sid} ended as {st.get('status')}")
    while True:  # the file can lag the ready status by a minute
        code, body = call(f"/snapshot/{sid}?format=json", key)
        if code == 200:
            return json.loads(body)
        time.sleep(15)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-page", type=int, default=30)
    ap.add_argument("--only", action="append")
    ap.add_argument("--from-file")
    a = ap.parse_args()
    pg = pages(a.only)
    if a.from_file:
        recs = json.load(open(a.from_file))
    else:
        key = os.environ.get("BRIGHTDATA_API_KEY")
        if not key:
            sys.exit("set BRIGHTDATA_API_KEY")
        groups = {}
        for u in sorted(pg):
            groups.setdefault(CAPS.get(u, a.per_page), []).append(u)
        print("at most", sum(c * len(us) for c, us in groups.items()), "records")
        recs = []
        for cap, us in sorted(groups.items()):
            recs += fetch(us, key, cap)

    rows = {r["id"]: r for r in load_jsonl(OUT)}
    new, dead, seen_firms = 0, [], set()
    for x in recs:
        src = ((x.get("discovery_input") or x.get("input") or {}).get("url") or "").rstrip("/").lower()
        firm = pg.get(src)
        if x.get("error") or x.get("error_code"):
            dead.append(f"{firm or src}: {x.get('error') or x.get('error_code')}")
            continue
        d = to_date(x.get("date_posted"))
        text = (x.get("post_text") or x.get("headline") or "").strip()
        rp = x.get("repost") if isinstance(x.get("repost"), dict) else {}
        orig, src_user = (rp.get("repost_text") or "").strip(), rp.get("repost_user_name") or rp.get("repost_user_id") or ""
        if orig and orig[:80] not in text:  # a repost: keep the firm's comment, then the post it shared
            text = (text + "\n\n" if text else "") + f"[Reposted from {src_user}]\n" + orig
        if not firm or not d or d < SINCE or not x.get("url") or not text:
            continue
        seen_firms.add(firm)
        iid = item_id(x["url"])
        open(os.path.join(TEXTS, iid + ".txt"), "w").write(text)
        first = next((l for l in text.split("\n") if len(l) > 12 and not l.startswith("[Reposted from")), text.split("\n")[0])
        new += iid not in rows
        rows[iid] = {"id": iid, "firm": firm, "channel": "linkedin", "url": x["url"], "date": str(d),
                     "title": first[:140] + ("…" if len(first) > 140 else ""), "author": x.get("user_name") or x.get("user_id") or "",
                     "outlet": "LinkedIn", "subtype": x.get("post_type") or "post", "reposted_from": src_user, "author_type": x.get("account_type") or "",
                     "likes": x.get("num_likes"), "comments": x.get("num_comments"), "words": len(text.split())}
    write_jsonl(OUT, sorted(rows.values(), key=lambda r: (r["firm"].lower(), r["date"]), reverse=False))
    print(f"{len(rows)} LinkedIn posts on file ({new} new) from {len(seen_firms)} pages this run")
    for f in sorted(set(pg.values()) - seen_firms):
        print("  no posts returned:", f)
    for b in dead:
        print("  error:", b)


if __name__ == "__main__":
    main()
