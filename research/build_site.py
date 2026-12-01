"""Build the search page's data file from data/corpus.jsonl.

site/items.json: one JSON array, one record per line. Full article text is not shipped: each record carries
up to 60 distinctive keywords from the text (TF-IDF) so search reaches past titles, plus the short key line.
site/meta.json: build date, counts, NVCA positions for the legend.

Usage: python3 build_site.py
"""
import json, math, os, re, sys
from collections import Counter
from datetime import date
ROOTDIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOTDIR, "collect"))
from common import load_jsonl

RROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(RROOT, "data")
SITE = os.path.join(RROOT, "site")
ROOT = ROOTDIR
STOP = set("""a about above after again against all also am an and any are as at be because been before being below between both but by
can could did do does doing down during each even every few for from further get gets got had has have having he her here hers him his
how i if in into is it its itself just like make makes made many may me more most much must my new no nor not now of off on once one only
or other our ours out over own per really said same say says see she should so some such than that the their them then there these they
this those through to too two under until up us use used using very via was way we well were what when where which while who whom why will
with would year years you your yours also across among around back still today time think going know want need lot lots kind thing things
first next last people company companies team teams work working build building world help helps based within without however yet""".split())


def tokens(text):
    return [w for w in re.findall(r"[a-z][a-z0-9'’-]{2,}", text.lower()) if w not in STOP and not w.isdigit()]


def main():
    rows = load_jsonl(os.path.join(DATA, "corpus.jsonl"))
    texts = {}
    df = Counter()
    for r in rows:
        p = os.path.join(DATA, "texts", r["id"] + ".txt")
        if os.path.exists(p):
            t = tokens(open(p).read())
            texts[r["id"]] = Counter(t)
            df.update(set(t))
    n = max(1, len(texts))
    issues = {i["id"]: i["label"] for i in json.load(open(os.path.join(ROOT, "config", "nvca_positions.json")))["issues"]}
    os.makedirs(SITE, exist_ok=True)
    with open(os.path.join(SITE, "items.json"), "w") as f:
        f.write("[\n")
        for k, r in enumerate(rows):
            kw = []
            tf = texts.get(r["id"])
            if tf:
                scored = sorted(((c * math.log(n / (1 + df[w])), w) for w, c in tf.items() if df[w] >= 2), reverse=True)
                kw = [w for _, w in scored[:35]]
            rec = {
                "i": r["id"], "d": r["date"], "s": r["source"], "k": r["stype"], "h": r["title"], "u": r["url"], "o": r["outlet"],
                "a": r["author"][:160], "af": r["affiliations"][:4], "tp": r["topics"], "is": r["issues"], "st": r["stance"],
                "y": r["key"] if r["key"] and r["key"][:60] not in r["title"] else "", "hl": r["highlights"], "ct": r["cites"], "kw": " ".join(kw),
            }
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + ("," if k < len(rows) - 1 else "") + "\n")
        f.write("]\n")
    meta = {"built": str(date.today()), "n": len(rows), "since": "2025-01-01", "issues": issues,
            "positions": {i["id"]: i["nvca"] for i in json.load(open(os.path.join(ROOT, "config", "nvca_positions.json")))["issues"]}}
    json.dump(meta, open(os.path.join(SITE, "meta.json"), "w"), ensure_ascii=False)
    import gzip, shutil
    with open(os.path.join(SITE, "items.json"), "rb") as fi, gzip.open(os.path.join(SITE, "items.json.gz"), "wb", 9) as fo:
        shutil.copyfileobj(fi, fo)
    import base64
    open(os.path.join(SITE, "items.gz.b64.txt"), "wb").write(base64.b64encode(open(os.path.join(SITE, "items.json.gz"), "rb").read()))
    print(len(rows), "items;", round(os.path.getsize(os.path.join(SITE, "items.json")) / 1e6, 1), "MB;",
          round(os.path.getsize(os.path.join(SITE, "items.json.gz")) / 1e6, 1), "MB gzipped")


if __name__ == "__main__":
    main()
