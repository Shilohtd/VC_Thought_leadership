"""Pickup counts: how widely a member's own piece was picked up by other outlets.

For essays and op-eds in data/corpus.jsonl (titles of 4+ words; top-25% members, plus any member's policy-relevant
or market-call pieces), searches Google News for the exact title from the publish date to 120 days after, and
counts distinct outlets other than the firm's own site. Press stories get their pickup from headline clustering in
classify.py instead. Results cached in data/raw/pickup.json (id -> {n, outlets, checked}).

Usage: python3 collect/pickup.py [--recheck-days 60]
"""
import json, os, re, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import feedparser
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, get, load_jsonl, members

OUT = os.path.join(RAW, "pickup.json")


def count(item, own):
    t = re.sub(r"[\"“”]", "", item["title"]).strip()
    d = date.fromisoformat(item["date"])
    firm = re.sub(r"\s*\(.*?\)", "", item["firms"][0]).strip()
    q = f'"{t}" "{firm}" after:{d - timedelta(days=1)} before:{min(d + timedelta(days=120), date.today() + timedelta(days=1))}'
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    _, body = get(url, min_gap=2.0, lane=str(hash(item["id"]) % 3))
    outlets = set()
    for e in feedparser.parse(body).entries:
        src = e.get("source", {})
        href, name = src.get("href", ""), src.get("title", "")
        if any(o and o in href for o in own):
            continue
        outlets.add(name or href)
    return sorted(outlets)


def main():
    recheck = int(sys.argv[sys.argv.index("--recheck-days") + 1]) if "--recheck-days" in sys.argv else 60
    done = json.load(open(OUT)) if os.path.exists(OUT) else {}
    top = {m["firm"] for m in members() if m.get("top25") == "Y"}
    dom = {m["firm"]: m["domain"].split("/")[0].replace("www.", "") for m in members()}
    todo = []
    for r in load_jsonl(os.path.join(DATA, "corpus.jsonl")):
        if r["kind"] not in ("Essay or insight", "Op-ed or column") or r["voice"] != "Member" or len(r["title"].split()) < 4:
            continue
        if not (set(r["firms"]) & top or r["issues"] or "Market call" in r["highlights"]):
            continue
        prev = done.get(r["id"])
        age = (date.today() - date.fromisoformat(r["date"])).days
        if prev and prev.get("q") != 2:
            pass  # recheck items counted before the firm name was added to the query
        elif prev and (age > 120 or (date.today() - date.fromisoformat(prev["checked"])).days < recheck):
            continue
        todo.append(r)
    print(len(todo), "pieces to check", flush=True)

    def one(r):
        try:
            return r["id"], count(r, [dom.get(f, "") for f in r["firms"]])
        except Exception as e:
            return r["id"], None

    with ThreadPoolExecutor(3) as ex:
        for i, (iid, outlets) in enumerate(ex.map(one, todo)):
            if outlets is not None:
                done[iid] = {"n": len(outlets), "outlets": outlets[:20], "checked": str(date.today()), "q": 2}
            if i % 100 == 0:
                json.dump(done, open(OUT, "w"))
                print(i, flush=True)
    json.dump(done, open(OUT, "w"))
    print("checked", len(todo), "; with 3+ outlets:", sum(1 for v in done.values() if v["n"] >= 3))


if __name__ == "__main__":
    main()
