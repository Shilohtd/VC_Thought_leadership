"""Institution publications via Google News site: search (covers sites that block scripts and gives a dated backfill).

For each institution in config/institutions.csv, searches its domain for innovation-policy terms in two-month windows,
keeps titles in scope, and writes research/data/raw/site_items.jsonl (title, date, link; text where fetchable later).
Usage: python3 research/collect/news_site.py START END [--only "Name"]
"""
import csv, json, os, re, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import feedparser
HERE = os.path.dirname(os.path.abspath(__file__))
RROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(RROOT), "collect"))
sys.path.insert(0, HERE)
from common import get, item_id, load_jsonl, slug, to_date, write_jsonl
from lexicon import prefilter

OUT = os.path.join(RROOT, "data", "raw", "site_items.jsonl")
CACHE = os.path.join(RROOT, "data", "raw", "gnews")
TERMS = '(innovation OR startups OR "venture capital" OR "R&D" OR entrepreneurship OR semiconductor OR patent OR "industrial policy" OR "research funding" OR "technology transfer" OR "tech hubs")'


def windows(start, end, months=2):
    out, d = [], start
    while d < end:
        m = d.month - 1 + months
        nxt = date(d.year + m // 12, m % 12 + 1, 1)
        out.append((d, min(nxt, end)))
        d = nxt
    return out


def one(inst, ws, we):
    dom = urllib.parse.urlparse(inst["site"]).netloc.replace("www.", "")
    path = os.path.join(CACHE, slug(inst["name"]), f"{ws}_{we}.xml")
    if os.path.exists(path) and we < date.today() - timedelta(days=3):
        body = open(path).read()
    else:
        q = f"site:{dom} {TERMS} after:{ws} before:{we}"
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
        import time
        body = None
        for attempt in range(4):
            try:
                _, body = get(url, min_gap=2.5, lane=str(hash(inst["name"]) % 2))
                break
            except Exception as e:
                time.sleep(90 * (attempt + 1))
        if body is None:
            print("skipped", inst["name"], ws, flush=True)
            return []
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(body)
    rows = []
    for e in feedparser.parse(body).entries:
        t = e.title
        src = e.get("source", {}).get("title", "")
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        t = re.sub(r"\s*\|\s*(Blogs?|Op-Eds?[^|]*|Reports?|Commentary|Testimony)\s*\|.*$", "", t).strip()
        t = re.sub(r"\s*[-|]\s*(Information Technology and Innovation Foundation|American Enterprise Institute.*|AEI)$", "", t).strip()
        d = to_date(e.get("published_parsed"))
        if not d or not (ws <= d <= we) or not prefilter(t) or len(t.split()) < 4:
            continue
        rows.append({"id": item_id(e.link), "institution": inst["name"], "itype": inst["type"], "channel": "institution",
                     "title": t, "date": str(d), "url": "", "gnews_url": e.link, "outlet": dom, "words": 0, "via": "google news"})
    return rows


def main():
    ws0, we0 = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    insts = [i for i in csv.DictReader(open(os.path.join(RROOT, "config", "institutions.csv"))) if not only or i["name"] == only]
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    jobs = [(i, a, b) for i in insts for a, b in windows(ws0, we0)]
    with ThreadPoolExecutor(2) as ex:
        for n, got in enumerate(ex.map(lambda j: one(*j) if True else None, jobs)):
            for r in got:
                rows.setdefault(r["id"], r)
            if n % 50 == 0:
                print(n, "/", len(jobs), len(rows), flush=True)
                write_jsonl(OUT, rows.values())
    write_jsonl(OUT, rows.values())
    print("site items:", len(rows))


if __name__ == "__main__":
    main()
