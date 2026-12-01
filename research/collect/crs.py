"""Congressional Research Service reports (congress.gov API; needs DATA_GOV_KEY).

Lists reports newest first, keeps those published in the window whose title or topics are in scope, then pulls the
detail record (summary, authors, topics) and the HTML text where congress.gov serves it.
Writes research/data/raw/crs_items.jsonl. Usage: python3 research/collect/crs.py START END
"""
import json, os, sys, urllib.parse
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
RROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(RROOT), "collect"))
sys.path.insert(0, HERE)
from common import extract, get, item_id, load_jsonl, to_date, write_jsonl
from lexicon import in_scope, prefilter

KEY = os.environ.get("DATA_GOV_KEY", "")
OUT = os.path.join(RROOT, "data", "raw", "crs_items.jsonl")
TEXTS = os.path.join(RROOT, "data", "texts")
TOPICS_OK = {"Science & Technology", "Economic Development", "Small Business", "Taxation", "Industry & Trade", "Financial Services",
             "Energy", "Defense", "Health Care", "Telecommunications & Internet", "Intellectual Property", "Immigration", "Education"}


def api(url):
    sep = "&" if "?" in url else "?"
    _, body = get(f"{url}{sep}api_key={KEY}&format=json", min_gap=0.8, timeout=60)
    return json.loads(body)


def main():
    if not KEY:
        print("DATA_GOV_KEY not set: CRS skipped")
        return
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    offset = 0
    while offset < 20000:
        lst = api(f"https://api.congress.gov/v3/crsreport?offset={offset}&limit=250&fromDateTime={ws}T00:00:00Z&toDateTime={we}T23:59:59Z").get("CRSReports", [])
        if not lst:
            break
        oldest = None
        for r in lst:
            d = to_date(r.get("publishDate"))
            oldest = d if (d and (oldest is None or d < oldest)) else oldest
            if not d or not (ws <= d <= we) or not prefilter(r.get("title", "")):
                continue
            try:
                det = api(r["url"]).get("CRSReport", {})
            except Exception:
                continue
            topics = [t.get("topic") for t in det.get("topics", [])]
            html_url = next((f["url"] for f in det.get("formats", []) if f.get("format") == "HTML"), "")
            text = ""
            if html_url:
                try:
                    _, h = get(html_url, min_gap=0.8, timeout=60)
                    text = extract(h, html_url)["text"]
                except Exception:
                    pass
            summ = (det.get("summary") or "").replace("Will suppress summary.", "").strip()
            if not in_scope(r["title"], summ + " " + text):
                continue
            url = f"https://www.congress.gov/crs-product/{r['id']}"
            iid = item_id(url)
            open(os.path.join(TEXTS, iid + ".txt"), "w").write((summ + "\n\n" + text).strip())
            rows[iid] = {"id": iid, "institution": "Congressional Research Service", "itype": "Government", "channel": "institution",
                         "title": r["title"], "date": str(d), "url": url, "outlet": "CRS " + r["id"], "author": ", ".join(a.get("author", "") for a in det.get("authors", [])),
                         "crs_topics": topics, "words": len(text.split())}
        print("offset", offset, "kept", len(rows), "oldest", oldest, flush=True)
        write_jsonl(OUT, rows.values())
        # list is ordered by update date, so keep paging until reports are well before the window
        offset += 250


if __name__ == "__main__":
    main()
