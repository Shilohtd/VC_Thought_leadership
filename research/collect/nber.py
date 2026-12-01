"""NBER working papers in the window: listing API, title/abstract prefilter, then the paper page for the full abstract.

Writes research/data/raw/nber_items.jsonl and abstracts to research/data/texts/.
Usage: python3 research/collect/nber.py START END
"""
import json, os, re, sys
from datetime import date, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
RROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(RROOT), "collect"))
sys.path.insert(0, HERE)
from common import extract, get, item_id, load_jsonl, write_jsonl
from lexicon import in_scope, prefilter

OUT = os.path.join(RROOT, "data", "raw", "nber_items.jsonl")
TEXTS = os.path.join(RROOT, "data", "texts")


def month_date(s):
    try:
        return datetime.strptime(s.strip(), "%B %Y").date()
    except Exception:
        return None


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    page, stop = 1, False
    while not stop and page < 200:
        _, body = get(f"https://www.nber.org/api/v1/working_page_listing/contentType/working_paper/_/_/search?page={page}&perPage=100", min_gap=1.0, timeout=60)
        res = json.loads(body).get("results", [])
        if not res:
            break
        for p in res:
            d = month_date(p.get("displaydate", ""))
            if d and d < date(ws.year, ws.month, 1):
                stop = True
                continue
            if not d or d > we:
                continue
            title = re.sub(r"<[^>]+>", "", p.get("title", ""))
            url = "https://www.nber.org" + p["url"]
            iid = item_id(url)
            if iid in rows or not prefilter(title + " " + (p.get("abstract") or "")):
                continue
            try:
                _, h = get(url, min_gap=1.0, timeout=40)
                m = re.search(r'<div class="page-header__intro-inner">(.*?)</div>', h, re.S)
                abs_ = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else extract(h, url)["text"][:3000]
                dm = re.search(r'"datePublished"\s*:\s*"([^"]+)"|citation_publication_date" content="([^"]+)"', h)
                pd = (dm.group(1) or dm.group(2))[:10].replace("/", "-") if dm else str(d)
            except Exception:
                abs_, pd = p.get("abstract") or "", str(d)
            if not in_scope(title, abs_):
                continue
            authors = ", ".join(re.sub(r"<[^>]+>", "", a) for a in p.get("authors", []))
            open(os.path.join(TEXTS, iid + ".txt"), "w").write(abs_)
            rows[iid] = {"id": iid, "institution": "NBER", "itype": "Working paper", "channel": "academic", "title": title, "date": pd if len(pd) == 10 else str(d),
                         "url": url, "outlet": "NBER Working Paper " + p["url"].split("/")[-1], "author": authors, "words": len(abs_.split())}
        print("page", page, "rows", len(rows), flush=True)
        write_jsonl(OUT, rows.values())
        page += 1


if __name__ == "__main__":
    main()
