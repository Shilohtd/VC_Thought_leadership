"""Merge research items into research/data/corpus.jsonl and categorize them.

Per item: source type, institution, authors, innovation-policy topics, NVCA issues touched, a short key line,
citations, and highlight flags. Stance on NVCA positions comes from research/data/reviews.jsonl (judgments made by
reading the item; see research/RUNBOOK.md); items that still need one go to research/data/review_queue.jsonl.
Usage: python3 research/classify.py
"""
import json, os, re, sys
from collections import Counter, defaultdict
RROOT = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(RROOT)
sys.path.insert(0, os.path.join(ROOT, "collect"))
sys.path.insert(0, os.path.join(RROOT, "collect"))
from common import load_jsonl, write_jsonl
from lexicon import TOPICS, topics_of

DATA = os.path.join(RROOT, "data")
POS = json.load(open(os.path.join(ROOT, "config", "nvca_positions.json")))
ISSUES = [(i, [re.compile(p, re.I) for p in i["patterns"]]) for i in POS["issues"]]
NOSTANCE = {"tariffs", "crypto", "defense", "accredited"}
NEWDATA = re.compile(r"\bnew (data ?set|data|survey|database|measure)|\bnovel (data ?set|data|measure)|we (construct|assemble|compile|build|collect) (a |an )?(new|novel|unique|comprehensive)|administrative (data|records)|newly (available|digitized|linked)", re.I)
VCRX = re.compile(r"venture capital|\bVCs?\b|venture[- ]backed|venture funds?|angel investors?|startup (financing|funding|investment)", re.I)
TYPES = {"Academic journal": "Academic journal", "Working paper": "Working paper", "Government": "Government report",
         "Think tank": "Think tank", "Foundation": "Think tank", "University center": "University center"}


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", re.sub(r"\s+", " ", text or "")) if 30 < len(s.strip()) < 600]


def clip(s, n=30):
    w = s.split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


def main():
    raw = []
    for f in ("academic_items", "nber_items", "inst_items", "site_items", "crs_items"):
        raw += load_jsonl(os.path.join(DATA, "raw", f + ".jsonl"))
    reviews = {r["id"]: r for r in load_jsonl(os.path.join(DATA, "reviews.jsonl"))}
    # one row per piece: the same title from the same institution found two ways (feed and news search) is one item
    seen, items = {}, []
    for r in raw:
        key = (r.get("institution", ""), re.sub(r"\W+", " ", r.get("title", "").lower()).strip()[:90])
        if key in seen:
            prev = seen[key]
            if not prev.get("url") and r.get("url"):
                prev.update({k: v for k, v in r.items() if v})
            continue
        seen[key] = r
        items.append(r)

    import csv as _csv
    urlkeep = {x["name"]: re.compile(x["url_keep"], re.I) for x in _csv.DictReader(open(os.path.join(RROOT, "config", "institutions.csv"))) if x.get("url_keep")}
    out, queue = [], []
    for r in items:
        if r.get("institution") in urlkeep and r.get("url") and not urlkeep[r["institution"]].search(r["url"]):
            continue  # agency site news that is not the research office's work
        p = os.path.join(DATA, "texts", r["id"] + ".txt")
        text = open(p).read() if os.path.exists(p) else ""
        title = r.get("title", "")
        blob = title + " " + text
        topics = topics_of(blob, long_text=len(text.split()) > 800) or topics_of(title)
        sents = sentences(text)
        issues, lines = [], {}
        for iss, rxs in ISSUES:
            head = [title] if any(rx.search(title) for rx in rxs) else []
            body = [s for s in sents if any(rx.search(s) for rx in rxs)]
            if head or len(body) >= 2 or (body and len(text.split()) < 400):
                issues.append(iss["id"])
                lines[iss["id"]] = [clip(x, 45) for x in (body or head)][:3]
        rev = reviews.get(r["id"], {})
        stance = rev.get("stance", {})
        stype = TYPES.get(r.get("itype"), r.get("itype", ""))
        key = rev.get("summary") or (clip(sents[0], 35) if sents and r["channel"] == "academic" else "")
        hl = []
        if any(v in ("breaks with NVCA", "mixed") for v in stance.values()):
            hl.append("Challenges NVCA position")
        if any(v == "supports NVCA" for v in stance.values()):
            hl.append("Supports NVCA position")
        if VCRX.search(title) or len(VCRX.findall(text)) >= 3:
            hl.append("About venture capital")
        if NEWDATA.search(text):
            hl.append("New data")
        out.append({"id": r["id"], "date": r.get("date", ""), "title": title, "url": r.get("url") or r.get("gnews_url", ""),
                    "source": r.get("institution", ""), "stype": stype, "author": r.get("author", ""), "outlet": r.get("outlet", ""),
                    "affiliations": r.get("affiliations", []), "topics": topics, "issues": issues, "stance": stance, "key": key,
                    "cites": r.get("cites", 0), "highlights": hl, "words": r.get("words", 0)})
        if set(issues) - NOSTANCE and r["id"] not in reviews:
            queue.append({"id": r["id"], "source": r.get("institution"), "stype": stype, "title": title, "url": out[-1]["url"],
                          "issues": [i for i in issues if i not in NOSTANCE], "evidence": {i: lines[i] for i in issues if i not in NOSTANCE}})
    # most cited: top decile by citations within each publication year, academic items only
    by_year = defaultdict(list)
    for x in out:
        if x["stype"] in ("Academic journal", "Working paper") and x["cites"]:
            by_year[x["date"][:4]].append(x["cites"])
    for x in out:
        cs = sorted(by_year.get(x["date"][:4], []), reverse=True)
        if cs and x["cites"] >= max(5, cs[max(0, len(cs) // 10 - 1)]):
            x["highlights"].append("Most cited")
    out.sort(key=lambda x: x["date"], reverse=True)
    write_jsonl(os.path.join(DATA, "corpus.jsonl"), out)
    write_jsonl(os.path.join(DATA, "review_queue.jsonl"), queue)
    print(len(out), "items;", len(queue), "awaiting stance review")
    print(Counter(x["stype"] for x in out))
    print(Counter(h for x in out for h in x["highlights"]))


if __name__ == "__main__":
    main()
