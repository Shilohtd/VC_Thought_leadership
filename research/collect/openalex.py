"""Academic articles via OpenAlex: leading economics, finance, management and policy journals.

Journals in config/journals.csv are resolved to OpenAlex source ids (cached in data/journal_ids.json). Every work
they published in the window is pulled with its abstract; items in scope (lexicon) are kept. General-science
journals (mode=search) are searched for innovation-policy terms instead of pulled whole.
Writes research/data/raw/academic_items.jsonl and abstracts to research/data/texts/.
Usage: python3 research/collect/openalex.py START END
"""
import csv, json, os, sys, urllib.parse
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
RROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(RROOT), "collect"))
sys.path.insert(0, HERE)
from common import get, item_id, load_jsonl, write_jsonl
from lexicon import in_scope

DATA = os.path.join(RROOT, "data")
OUT = os.path.join(DATA, "raw", "academic_items.jsonl")
TEXTS = os.path.join(DATA, "texts")
IDS = os.path.join(DATA, "journal_ids.json")
API = "https://api.openalex.org"
MAILTO = ""  # polite pool needs an email; left blank on purpose (no personal email in requests)
SEARCH = '"venture capital" OR entrepreneurship OR "innovation policy" OR "research and development" OR "technology transfer" OR "science funding" OR startups OR "industrial policy"'


def api(path, params):
    import time
    q = urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            _, body = get(f"{API}{path}?{q}", min_gap=0.3, timeout=60)
            return json.loads(body)
        except Exception as e:
            print("retry", path, e, flush=True)
            time.sleep(10 * (attempt + 1))
    return {}


def resolve(journals):
    ids = json.load(open(IDS)) if os.path.exists(IDS) else {}
    for j in journals:
        if j["name"] in ids:
            continue
        res = api("/sources", {"search": j["name"], "per-page": 5}).get("results", [])
        exact = [r for r in res if r["display_name"].lower() == j["name"].lower()] or res[:1]
        ids[j["name"]] = exact[0]["id"].split("/")[-1] if exact else None
        print("journal", j["name"], "->", exact[0]["display_name"] if exact else None, flush=True)
    json.dump(ids, open(IDS, "w"), indent=1)
    return ids


def abstract(w):
    inv = w.get("abstract_inverted_index") or {}
    pos = sorted((p, word) for word, ps in inv.items() for p in ps)
    return " ".join(word for _, word in pos)


def works(source_id, ws, we, search=None):
    cursor = "*"
    while cursor:
        f = f"primary_location.source.id:{source_id},from_publication_date:{ws},to_publication_date:{we},type:article|preprint|review|report"
        params = {"filter": f, "per-page": 200, "cursor": cursor,
                  "select": "id,doi,title,publication_date,authorships,abstract_inverted_index,cited_by_count,primary_location,type,fwci"}
        if search:
            params["search"] = search
        d = api("/works", params)
        for w in d.get("results", []):
            yield w
        cursor = d.get("meta", {}).get("next_cursor")
        if not d.get("results"):
            break


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    journals = list(csv.DictReader(open(os.path.join(RROOT, "config", "journals.csv"))))
    ids = resolve(journals)
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    os.makedirs(TEXTS, exist_ok=True)
    for j in journals:
        sid = ids.get(j["name"])
        if not sid:
            continue
        n = kept = 0
        for w in works(sid, ws, we, SEARCH if j["mode"] == "search" else None):
            n += 1
            title = w.get("title") or ""
            abs_ = abstract(w)
            if not title or not in_scope(title, abs_):
                continue
            url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w["id"]
            iid = item_id(url)
            authors = [a["author"]["display_name"] for a in w.get("authorships", [])][:8]
            insts = sorted({i["display_name"] for a in w.get("authorships", []) for i in a.get("institutions", [])})[:6]
            open(os.path.join(TEXTS, iid + ".txt"), "w").write(abs_)
            rows[iid] = {"id": iid, "institution": j["name"], "itype": "Academic journal", "channel": "academic", "title": title,
                         "date": w.get("publication_date", ""), "url": url, "outlet": j["name"], "author": ", ".join(authors),
                         "affiliations": insts, "cites": w.get("cited_by_count", 0), "fwci": w.get("fwci"), "words": len(abs_.split()),
                         "openalex": w["id"]}
            kept += 1
        print(f"{j['name']}: {n} works, {kept} in scope", flush=True)
        write_jsonl(OUT, rows.values())


if __name__ == "__main__":
    main()
