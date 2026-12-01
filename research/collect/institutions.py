"""Government agencies, think tanks, foundations and university centers: their own publications.

Discovers each site's feeds and sitemaps (cached in research/data/sources.json), gathers posts dated in the window,
keeps only those in scope (lexicon.in_scope on title, then on text), fetches and extracts text.
Sites that block automated requests are covered by news.py (Google News site: search) instead.
Writes research/data/raw/inst_items.jsonl and texts to research/data/texts/.

Usage: python3 research/collect/institutions.py START END [--only "Name"] [--rediscover]
"""
import csv, json, os, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
RROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(RROOT), "collect"))
sys.path.insert(0, HERE)
import common
from common import extract, get, item_id, load_jsonl, to_date, write_jsonl
import discover, firm_content
from lexicon import in_scope, prefilter

DATA = os.path.join(RROOT, "data")
TEXTS = os.path.join(DATA, "texts")
OUT = os.path.join(DATA, "raw", "inst_items.jsonl")
SRC = os.path.join(DATA, "sources.json")
NO_SITEMAP = {"census.gov", "uspto.gov", "sec.gov", "home.treasury.gov", "bea.gov", "federalreserve.gov", "rand.org", "cfr.org", "atlanticcouncil.org", "csis.org"}
os.makedirs(TEXTS, exist_ok=True)
firm_content.PAGES = os.path.join(DATA, "raw", "pages")
firm_content.TEXTS = TEXTS
firm_content.CORP = {}


def institutions():
    return list(csv.DictReader(open(os.path.join(RROOT, "config", "institutions.csv"))))


def run(inst, src, ws, we, cap=600):
    host = urllib.parse.urlparse(inst["site"]).netloc.replace("www.", "")
    s = dict(src)
    if host in NO_SITEMAP:
        s["sitemaps"] = []
    cands = firm_content.candidates(inst["name"], s, ws, we, cap)
    # cheap pre-filter on title or URL slug before fetching anything
    keep = [c for c in cands if in_scope((c.get("title") or "") + " " + urllib.parse.urlparse(c["url"]).path.replace("-", " "))
]
    pairs, pages = [], {}
    for c in keep:
        try:
            iid, pg = firm_content.fetch_page(c)
            pairs.append((iid, c))
            pages[iid] = pg
        except Exception:
            pass
    rows = firm_content.finalize(inst["name"], pairs, pages, ws, we, allow_render=False)
    out = []
    for r in rows:
        text = open(os.path.join(TEXTS, r["id"] + ".txt")).read()
        if not in_scope(r["title"], text):
            continue
        r.update({"institution": inst["name"], "itype": inst["type"], "channel": "institution"})
        r.pop("firm", None)
        out.append(r)
    return len(cands), out


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    srcs = json.load(open(SRC)) if os.path.exists(SRC) else {}
    insts = [i for i in institutions() if not only or i["name"] == only]
    for i in insts:
        if i["name"] not in srcs or "--rediscover" in sys.argv:
            srcs[i["name"]] = discover.discover({"firm": i["name"], "site": i["site"], "domain": urllib.parse.urlparse(i["site"]).netloc})
            print("discovered", i["name"], len(srcs[i["name"]]["feeds"]), len(srcs[i["name"]]["sitemaps"]), srcs[i["name"]]["error"][:60], flush=True)
    json.dump(srcs, open(SRC, "w"), indent=1, sort_keys=True)
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    with ThreadPoolExecutor(10) as ex:
        futs = {ex.submit(run, i, srcs[i["name"]], ws, we): i["name"] for i in insts}
        for n, fu in enumerate(as_completed(futs)):
            try:
                nc, got = fu.result()
            except Exception as e:
                print("ERR", futs[fu], e, flush=True)
                continue
            for r in got:
                rows[r["id"]] = r
            print(f"{n+1}/{len(insts)} {futs[fu]}: candidates={nc} kept={len(got)}", flush=True)
            write_jsonl(OUT, rows.values())
    write_jsonl(OUT, rows.values())


if __name__ == "__main__":
    main()
