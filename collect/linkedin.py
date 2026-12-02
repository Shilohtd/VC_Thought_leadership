"""Collect posts from member firms' LinkedIn company pages through Bright Data's LinkedIn posts scraper.

LinkedIn needs a login, so the other collectors can't reach it. Bright Data's Scraper API reads the
public company feed and returns one record per post (dataset gd_lyy3tktm25m4avu764, discover by company URL).
Records are billed per post; the free tier covers 5,000 a month, so keep pages x PER_PAGE under that.

Pages come from config/linkedin_pages.csv (firm, linkedin_url, note, per_page). Rows with no linkedin_url are skipped.
`firm` must match a name in data/members.csv. per_page, when filled, replaces --per-page for that firm. Each page's
per_page is fitted to what it posts (about 1.5 times a normal month, at least 10): a page asked for more than it
posted simply returns older posts, which are billed and add nothing. Refit a page when its count for a month reaches its cap.

People: with --people the same run reads config/linkedin_people.csv (person, firm, member, linkedin_url, per_page, note)
and pulls each person's profile feed. A profile feed mixes in posts the person only reacted to, so only posts the
person wrote or reposted are kept. People at member firms (member = Y, firm as in data/members.csv) go to
data/raw/linkedin_people_items.jsonl, which classify.py reads. Everyone else on the watch list goes to
data/raw/linkedin_watch_items.jsonl, which stays out of the member corpus.
A profile gives up only its 10 or so most recent own posts per pull, whatever per_page or date range is asked for
(tested 2026-12-02), so per_page above 30 buys nothing for people; run --people more often instead.

Usage:
    BRIGHTDATA_API_KEY=... python3 collect/linkedin.py [--people] [--per-page 30] [--only "<firm or person>" ...]
    python3 collect/linkedin.py [--people] --from-file snapshot.json     (a snapshot already downloaded as JSON)

Writes data/raw/linkedin_items.jsonl (merged with what is already there, keyed by post) and data/texts/<id>.txt,
which classify.py picks up as channel "linkedin". The API key is read from the environment only; never commit it.
"""
import argparse, csv, json, os, sys, time, urllib.request
from datetime import date
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, ROOT, SINCE, item_id, load_jsonl, members, to_date, write_jsonl

API = "https://api.brightdata.com/datasets/v3"
DATASET = "gd_lyy3tktm25m4avu764"
TEXTS = os.path.join(DATA, "texts")
OUT = os.path.join(RAW, "linkedin_items.jsonl")
PAGES = os.path.join(ROOT, "config", "linkedin_pages.csv")
PEOPLE = os.path.join(ROOT, "config", "linkedin_people.csv")
OUT_PEOPLE = os.path.join(RAW, "linkedin_people_items.jsonl")
OUT_WATCH = os.path.join(RAW, "linkedin_watch_items.jsonl")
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


def people(only=None, everyone=False):
    """profile url -> (person, firm, is_member). cadence = monthly rows are pulled only in the first week of a month
    (the monthly run); they post 10 times a month or less, so one pull covers them."""
    names = {m["firm"] for m in members()}
    out = {}
    for r in csv.DictReader(open(PEOPLE, newline="", encoding="utf-8-sig")):
        u = (r.get("linkedin_url") or "").strip().rstrip("/").lower()
        if not u or (only and r["person"] not in only):
            continue
        if (r.get("cadence") or "").strip().lower() == "monthly" and date.today().day > 7 and not everyone and not only:
            continue
        mem = (r.get("member") or "").strip().upper() == "Y"
        if mem and r["firm"] not in names:
            print("  marked member but firm is not in members.csv, skipped:", r["person"], r["firm"])
            continue
        out[u] = (r["person"], r["firm"], mem)
        if (r.get("per_page") or "").strip().isdigit():
            CAPS[u] = int(r["per_page"])
    return out


def call(path, key, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.status, r.read().decode("utf-8", "ignore")


def fetch(groups, key, by="company_url"):
    """groups: {cap: [urls]}. Triggers one snapshot per cap, then waits for all of them."""
    sids = []
    for cap, urls in sorted(groups.items()):
        _, body = call(f"/trigger?dataset_id={DATASET}&include_errors=true&type=discover_new&discover_by={by}&limit_per_input={cap}",
                       key, [{"url": u} for u in urls])
        sids.append(json.loads(body)["snapshot_id"])
        print("snapshot", sids[-1], "for", len(urls), "inputs at", cap, "each")
    recs = []
    for sid in sids:
        while True:
            st = json.loads(call("/progress/" + sid, key)[1])
            if st.get("status") not in ("starting", "running", "building"):
                break
            time.sleep(30)
        if st.get("status") != "ready":
            print(f"  snapshot {sid} ended as {st.get('status')}; skipped")
            continue
        while True:  # the file can lag the ready status by a minute
            code, body = call(f"/snapshot/{sid}?format=json", key)
            if code == 200:
                recs += json.loads(body)
                break
            time.sleep(15)
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-page", type=int, default=30)
    ap.add_argument("--only", action="append")
    ap.add_argument("--from-file")
    ap.add_argument("--people", action="store_true")
    ap.add_argument("--save-raw")
    ap.add_argument("--everyone", action="store_true", help="with --people: include monthly-cadence people on any day")
    ap.add_argument("--only-file", help="a text file of firm or person names, one per line")
    ap.add_argument("--max-cap", type=int, help="clamp every page's cap to this for one run")
    a = ap.parse_args()
    if a.only_file:
        a.only = (a.only or []) + [l.strip() for l in open(a.only_file) if l.strip()]
    ppl = people(a.only, a.everyone) if a.people else {}
    pg = {u: v[1] for u, v in ppl.items()} if a.people else pages(a.only)
    if a.from_file:
        recs = json.load(open(a.from_file))
    else:
        key = os.environ.get("BRIGHTDATA_API_KEY")
        if not key:
            sys.exit("set BRIGHTDATA_API_KEY")
        groups = {}
        for u in sorted(pg):
            cap = CAPS.get(u, a.per_page)
            groups.setdefault(min(cap, a.max_cap) if a.max_cap else cap, []).append(u)
        print("at most", sum(c * len(us) for c, us in groups.items()), "records")
        recs = fetch(groups, key, "profile_url" if a.people else "company_url")
        if a.save_raw:
            json.dump(recs, open(a.save_raw, "w"))

    if a.people:
        return store_people(recs, ppl)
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


def store_people(recs, ppl):
    outs = {True: {r["id"]: r for r in load_jsonl(OUT_PEOPLE)}, False: {r["id"]: r for r in load_jsonl(OUT_WATCH)}}
    new, dead, seen, dropped = 0, [], set(), 0
    for x in recs:
        src = ((x.get("discovery_input") or x.get("input") or {}).get("url") or "").rstrip("/").lower()
        who = ppl.get(src)
        if x.get("error") or x.get("error_code"):
            dead.append(f"{who[0] if who else src}: {x.get('error') or x.get('error_code')}")
            continue
        if not who:
            continue
        if (x.get("user_id") or "").lower() != src.rsplit("/", 1)[-1]:
            dropped += 1  # someone else's post that this person reacted to
            continue
        person, firm, mem = who
        d = to_date(x.get("date_posted"))
        text = (x.get("post_text") or x.get("headline") or "").strip()
        rp = x.get("repost") if isinstance(x.get("repost"), dict) else {}
        orig, src_user = (rp.get("repost_text") or "").strip(), rp.get("repost_user_name") or rp.get("repost_user_id") or ""
        if orig and orig[:80] not in text:
            text = (text + "\n\n" if text else "") + f"[Reposted from {src_user}]\n" + orig
        if not d or d < SINCE or not x.get("url") or not text:
            continue
        seen.add(person)
        iid = item_id(x["url"])
        open(os.path.join(TEXTS, iid + ".txt"), "w").write(text)
        first = next((l for l in text.split("\n") if len(l) > 12 and not l.startswith("[Reposted from")), text.split("\n")[0])
        new += iid not in outs[mem]
        outs[mem][iid] = {"id": iid, "firm": firm, "channel": "linkedin", "url": x["url"], "date": str(d),
                          "title": first[:140] + ("…" if len(first) > 140 else ""), "author": person, "outlet": "LinkedIn",
                          "subtype": "personal repost" if x.get("post_type") == "repost" else "personal", "reposted_from": src_user,
                          "author_type": "Person", "followers": x.get("user_followers"), "likes": x.get("num_likes"),
                          "comments": x.get("num_comments"), "words": len(text.split())}
    for mem, path in ((True, OUT_PEOPLE), (False, OUT_WATCH)):
        write_jsonl(path, sorted(outs[mem].values(), key=lambda r: (r["author"].lower(), r["date"])))
    print(f"{len(outs[True])} member-firm and {len(outs[False])} watch-list posts on file ({new} new) from {len(seen)} people this run; "
          f"{dropped} posts by others dropped")
    for n in sorted({v[0] for v in ppl.values()} - seen):
        print("  no posts returned:", n)
    for b in dead:
        print("  error:", b)


if __name__ == "__main__":
    main()
