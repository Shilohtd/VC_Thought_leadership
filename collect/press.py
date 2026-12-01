"""Press coverage, quotes and op-eds mentioning each member, via Google News RSS search.

Top-25% firms: quarterly windows; others: half-year windows (Google News caps each query at ~100 results).
Each query is cached in data/raw/press/<slug>/<window>.xml so runs resume and monthly runs only fetch new windows.
Writes data/raw/press_items.jsonl (one row per article per firm).

Usage: python3 collect/press.py START END [--firms "A,B"]
"""
import json, os, re, sys, time, urllib.parse
from datetime import date, timedelta
import feedparser
sys.path.insert(0, os.path.dirname(__file__))
from common import RAW, get, item_id, members, slug, to_date, write_jsonl, load_jsonl

GENERIC = re.compile(r"\b(ventures?|capital|partners|vc|fund|investments?|equity|holdings|growth)\b", re.I)
OUT = os.path.join(RAW, "press_items.jsonl")
CACHE = os.path.join(RAW, "press")


def windows(start, end, months):
    out, d = [], start
    while d < end:
        m = d.month - 1 + months
        nxt = date(d.year + m // 12, m % 12 + 1, 1)
        out.append((d, min(nxt, end)))
        d = nxt
    return out


def _overrides():
    import csv
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "press_queries.csv")
    return {r["firm"]: r["query"] for r in csv.DictReader(open(p))} if os.path.exists(p) else {}


OVR = _overrides()


def query_for(firm):
    if firm in OVR:
        return OVR[firm]
    name = re.sub(r"\s*\(.*?\)", "", firm).strip()
    q = f'"{name}"'
    if not GENERIC.search(name) or len(name) <= 6:
        q += " (venture OR investor OR VC OR startup)"
    return q


def fetch(firm, ws, we):
    import hashlib
    qh = "" if firm not in OVR else "_" + hashlib.sha1(OVR[firm].encode()).hexdigest()[:6]
    path = os.path.join(CACHE, slug(firm), f"{ws}_{we}{qh}.xml")
    if os.path.exists(path) and we < date.today() - timedelta(days=3):
        return open(path).read()
    q = f"{query_for(firm)} after:{ws} before:{we}"
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    for attempt in range(3):
        try:
            _, body = get(url, min_gap=2.0, lane=str(hash(firm) % 3))
            break
        except Exception as e:
            if "429" in str(e) or "503" in str(e):
                time.sleep(60 * (attempt + 1))
            else:
                raise
    else:
        raise RuntimeError("rate limited")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(body)
    return body


def parse(firm, body):
    rows = []
    for e in feedparser.parse(body).entries:
        title = e.title
        outlet = e.get("source", {}).get("title", "")
        if outlet and title.endswith(" - " + outlet):
            title = title[: -len(outlet) - 3]
        d = to_date(e.get("published_parsed"))
        snippet = re.sub(r"<[^>]+>", " ", e.get("summary", ""))
        rows.append({
            "id": item_id(e.link), "firm": firm, "channel": "press", "title": title.strip(), "outlet": outlet,
            "outlet_url": e.get("source", {}).get("href", ""), "date": str(d) if d else "", "gnews_url": e.link,
            "url": "", "q": OVR.get(firm, ""), "snippet": re.sub(r"\s+", " ", snippet).strip()[:400],
        })
    return rows


def main():
    start, end = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    only = None
    if "--firms" in sys.argv:
        only = set(sys.argv[sys.argv.index("--firms") + 1].split(","))
    rows = {(r["id"], r["firm"]): r for r in load_jsonl(OUT) if r["firm"] not in OVR or r.get("q") == OVR[r["firm"]]}
    ms = [m for m in members() if not only or m["firm"] in only]
    ms.sort(key=lambda m: m.get("top25") != "Y")
    from concurrent.futures import ThreadPoolExecutor

    def one(m):
        firm, got = m["firm"], []
        for ws, we in windows(start, end, 3 if m.get("top25") == "Y" else 12):
            try:
                got += parse(firm, fetch(firm, ws, we))
            except Exception as e:
                print("ERR", firm, ws, e, flush=True)
        return firm, got

    with ThreadPoolExecutor(3) as ex:
        for i, (firm, got) in enumerate(ex.map(one, ms)):
            n = 0
            for r in got:
                key = (r["id"], firm)
                if key not in rows:
                    rows[key] = r
                    n += 1
            print(f"{i+1}/{len(ms)} {firm}: +{n}", flush=True)
            if i % 20 == 0:
                write_jsonl(OUT, rows.values())
    write_jsonl(OUT, rows.values())


if __name__ == "__main__":
    main()
