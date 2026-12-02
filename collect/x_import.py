"""Import posts on X gathered outside this pipeline (X needs a login, so the collectors can't reach it).

Drop CSV files into x_intake/ with these columns (header row required):
    firm, person, handle, date (YYYY-MM-DD), url, text
`firm` must match a name in data/members.csv. One row per post or thread (join a thread's posts into one text).
This script validates the rows and writes data/raw/x_items.jsonl, which classify.py picks up as channel "x".

Usage: python3 collect/x_import.py
"""
import csv, glob, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, ROOT, item_id, members, to_date, write_jsonl

TEXTS = os.path.join(DATA, "texts")


def main():
    names = {m["firm"] for m in members()}
    rows, bad = {}, []
    for path in sorted(p for p in glob.glob(os.path.join(ROOT, "x_intake", "*.csv")) if not os.path.basename(p).startswith("handles")):
        for n, r in enumerate(csv.DictReader(open(path, newline="", encoding="utf-8-sig")), 2):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            d = to_date(r.get("date"))
            if r.get("firm") not in names or not d or not r.get("url", "").startswith("http") or not r.get("text"):
                bad.append(f"{os.path.basename(path)} line {n}: {r.get('firm')!r} {r.get('date')!r} {r.get('url', '')[:60]!r}")
                continue
            iid = item_id(r["url"])
            open(os.path.join(TEXTS, iid + ".txt"), "w").write(r["text"])
            first = r["text"].split("\n")[0]
            rows[iid] = {"id": iid, "firm": r["firm"], "channel": "x", "url": r["url"], "date": str(d),
                         "title": (first[:140] + ("…" if len(first) > 140 else "")), "author": r.get("person", ""),
                         "outlet": "X" + (f" @{r['handle'].lstrip('@')}" if r.get("handle") else ""), "words": len(r["text"].split())}
    write_jsonl(os.path.join(RAW, "x_items.jsonl"), rows.values())
    print(f"{len(rows)} X posts imported; {len(bad)} rows rejected")
    for b in bad[:50]:
        print("  rejected:", b)


if __name__ == "__main__":
    main()
