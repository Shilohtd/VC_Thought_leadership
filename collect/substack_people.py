"""Find personal Substack newsletters of member people by name, and keep only those tied to the person's firm.

For each person in data/people.csv: Substack profile search; a profile counts only if its name matches exactly and it
runs a publication. The tie to the member firm must show in the profile bio, the publication's name, description or
hero text, or in the titles, subtitles or text of its recent posts (the firm's name or alias). Ties found are written
with the evidence; untied matches are listed separately for a person to check, never used.

Writes data/substack_people.csv. Usage: python3 collect/substack_people.py [--only "Firm"]
"""
import csv, json, os, re, sys, urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, extract, get

OUT = os.path.join(DATA, "substack_people.csv")
CACHE = os.path.join(DATA, "raw", "substack_search.json")


def firm_rx(firm, aliases):
    name = re.sub(r"\s*\(.*?\)", "", firm).strip()
    alts = [name] + aliases.get(firm, [])
    return re.compile(r"(?<![\w])(" + "|".join(re.escape(a) for a in alts) + r")(?![\w])", re.I)


def search(name, cache):
    if name in cache:
        return cache[name]
    try:
        _, body = get("https://substack.com/api/v1/profile/search?" + urllib.parse.urlencode({"query": name, "page": 0}), min_gap=1.1, timeout=20,
                      lane=str(hash(name) % 3))
        res = json.loads(body).get("results", [])
    except Exception:
        return None
    keep = []
    for r in res:
        if (r.get("name") or "").strip().lower() != name.lower():
            continue
        pubs = [{"name": pu["publication"].get("name", ""), "sub": pu["publication"].get("subdomain"), "domain": pu["publication"].get("custom_domain"),
                 "hero": pu["publication"].get("hero_text") or "", "role": pu.get("role")}
                for pu in r.get("publicationUsers", []) if pu.get("publication") and pu.get("role") in ("admin", "contributor") and pu.get("public", True)]
        if pubs:
            keep.append({"handle": r.get("handle"), "bio": r.get("bio") or "", "pubs": pubs})
    cache[name] = keep
    return keep


def tie(firm_re, prof, pub):
    for label, text in (("profile bio", prof["bio"]), ("publication name", pub["name"]), ("publication description", pub["hero"])):
        if firm_re.search(text or ""):
            return label
    base = f"https://{pub['domain']}" if pub.get("domain") else f"https://{pub['sub']}.substack.com"
    try:
        _, body = get(base + "/api/v1/archive?sort=new&limit=20", min_gap=1.0, timeout=20)
        posts = json.loads(body)
        posts = posts.get("posts", []) if isinstance(posts, dict) else posts
    except Exception:
        return None
    for p in posts:
        if firm_re.search((p.get("title") or "") + " " + (p.get("subtitle") or "") + " " + (p.get("description") or "")):
            return "post title: " + (p.get("canonical_url") or "")
    for p in posts[:3]:
        try:
            _, h = get(p["canonical_url"], min_gap=1.0, timeout=20)
            if firm_re.search(extract(h, p["canonical_url"])["text"]):
                return "post text: " + p["canonical_url"]
        except Exception:
            pass
    return None


def main():
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    aliases = defaultdict(list)
    for a in csv.DictReader(open(os.path.join(os.path.dirname(DATA), "config", "aliases.csv"))):
        aliases[a["firm"]].append(a["alias"])
    people = []
    for fn in ("people.csv", "people_harvested.csv"):
        if os.path.exists(os.path.join(DATA, fn)):
            people += [r for r in csv.DictReader(open(os.path.join(DATA, fn))) if not only or r["firm"] == only]
    from person_channels import clean_person
    cleaned = []
    for r in people:
        n = clean_person(r["person"])
        if n:
            cleaned.append({"person": n, "firm": r["firm"]})
    people = list({(r["person"], r["firm"]): r for r in cleaned}.values())
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    tie_cache_p = os.path.join(DATA, "raw", "substack_ties.json")
    ties = json.load(open(tie_cache_p)) if os.path.exists(tie_cache_p) else {}
    from common import members
    top = {m["firm"] for m in members() if m.get("top25") == "Y"}
    people.sort(key=lambda r: (r["firm"] not in top, r["firm"], r["person"]))
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    todo = [p for p in people if p["person"] not in cache]
    print(len(people), "people;", len(todo), "still to search", flush=True)
    todo = todo[:limit]

    def one(p):
        search(p["person"], cache)
        out = []
        for prof in cache.get(p["person"]) or []:
            rx = firm_rx(p["firm"], aliases)
            for pub in prof["pubs"]:
                k = f"{p['firm']}|{pub.get('sub')}|{pub.get('domain')}"
                if k not in ties:
                    ties[k] = tie(rx, prof, pub) or ""
        return out

    with ThreadPoolExecutor(3) as ex:
        for i, _ in enumerate(ex.map(one, todo)):
            if i % 100 == 0:
                json.dump(cache, open(CACHE, "w"))
                json.dump(ties, open(tie_cache_p, "w"))
                print("searched", i, flush=True)
    json.dump(cache, open(CACHE, "w"))
    json.dump(ties, open(tie_cache_p, "w"))
    out = []
    for p in people:
        for prof in cache.get(p["person"]) or []:
            for pub in prof["pubs"]:
                k = f"{p['firm']}|{pub.get('sub')}|{pub.get('domain')}"
                if k not in ties:
                    continue
                url = f"https://{pub['domain']}" if pub.get("domain") else f"https://{pub['sub']}.substack.com"
                out.append({"firm": p["firm"], "person": p["person"], "publication": pub["name"], "url": url,
                            "tie": ties[k], "status": "verified" if ties[k] else "unverified"})
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["firm", "person", "publication", "url", "tie", "status"])
        w.writeheader()
        w.writerows(out)
    print(sum(1 for o in out if o["status"] == "verified"), "verified;", sum(1 for o in out if o["status"] != "verified"), "unverified")


if __name__ == "__main__":
    main()
