"""Writing published under member people's own names: personal Substacks, Medium pages, beehiiv newsletters, blogs.

Channels come from data/people_links.csv (linked from the firm's own team or bio page) and the verified rows of
data/substack_people.csv. Each channel is collected like firm content, credited to the person and their firm.
Writes data/person_sources.json and data/raw/person_items.jsonl.
Usage: python3 collect/person_channels.py START END
"""
import csv, json, os, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, load_jsonl, write_jsonl
import discover, firm_content, people_links
import re

OUT = os.path.join(RAW, "person_items.jsonl")
SRC = os.path.join(DATA, "person_sources.json")


TITLE_GLUE = re.compile(r"(Partner|Principal|Investor|Venture|Analyst|Associate|Advisor|Founder|Director|Managing|General|Operating|Scout|Fellow|Investing)$")


def clean_person(p):
    """Team pages often glue the title onto the name ("Mike MargPartner"); return the name, or None if it isn't one."""
    toks = p.split()
    if toks:
        toks[-1] = TITLE_GLUE.sub("", toks[-1]) or toks[-1]
    name = " ".join(t for t in toks if t)
    if not people_links.NAMEISH.match(name) or people_links.BADNAME.search(name) or re.search(r"\b(US|FAQ|CRS|Site|Kit|Letter|More|Seed|Main|Signal|Supply|Human|Spatial|Intelligence|Power|Robotics|Systems|Communications|Semiconductor|Therapeutics|Oncology|Bio|Health|Labs|Inc|AI|Medical|Pharma|Energy|Capital|Fund)\b", name):
        return None
    return name


def ident(kind, url):
    u = urllib.parse.urlparse(url)
    if kind == "medium":
        return u.path.strip("/").split("/")[0].lstrip("@") if u.netloc in ("medium.com", "www.medium.com") else u.netloc.split(".")[0]
    if kind in ("substack", "beehiiv"):
        return u.netloc.split(".")[0] if u.netloc not in ("substack.com",) else u.path.strip("/").lstrip("@")
    return u.netloc.replace("www.", "").split(".")[0]


def channel_root(kind, url):
    u = urllib.parse.urlparse(url)
    if kind == "medium" and u.netloc in ("medium.com", "www.medium.com"):
        return "https://medium.com/@" + ident(kind, url)
    return f"{u.scheme or 'https'}://{u.netloc}"


AMBIGUOUS = {r["firm"] for r in csv.DictReader(open(os.path.join(os.path.dirname(DATA), "config", "press_queries.csv")))}


def build_sources():
    srcs = {}

    def add(firm, person, kind, url, evidence):
        key = f"{person}|{firm}"
        s = srcs.setdefault(key, {"firm": firm, "person": person, "substack": [], "medium": [], "beehiiv": [], "feeds": [], "sitemaps": [], "blogs": [], "evidence": []})
        if url not in s[kind]:
            s[kind].append(url)
            s["evidence"].append(evidence)

    p = os.path.join(DATA, "people_links.csv")
    if os.path.exists(p):
        for r in csv.DictReader(open(p)):
            if r["kind"] == "x":
                continue
            person = clean_person(r["person"])
            if not person:
                continue
            # the channel must carry the person's name (subdomain, handle or domain), or it is someone else's
            if not people_links.handle_matches(ident(r["kind"], r["value"]), person):
                continue
            add(r["firm"], person, {"blog": "blogs"}.get(r["kind"], r["kind"]), channel_root(r["kind"], r["value"]), r["evidence"])
    p = os.path.join(DATA, "substack_people.csv")
    if os.path.exists(p):
        for r in csv.DictReader(open(p)):
            if r["status"] != "verified":
                continue
            # a firm name turning up in some post is weak evidence for one-word or common-word names (Revolution,
            # Headline, Matrix): for those, only the profile bio or publication itself counts
            if r["tie"].startswith("post") and (r["firm"] in AMBIGUOUS or len(r["firm"].split()) == 1):
                continue
            add(r["firm"], r["person"], "substack", r["url"], "Substack profile tied to firm by " + r["tie"])
    # a firm's own publication is already collected as firm content; don't credit it to one person
    firm_src = json.load(open(os.path.join(DATA, "sources.json")))
    stems = {m["firm"]: m["domain"].split("/")[0].replace("www.", "").split(".")[0].lower() for m in __import__("common").members()}
    for k in list(srcs):
        s = srcs[k]
        fs = firm_src.get(s["firm"], {})
        own = {u.rstrip("/").lower() for u in fs.get("substack", []) + fs.get("medium", []) + fs.get("beehiiv", [])}
        for kind in ("substack", "medium", "beehiiv", "blogs"):
            s[kind] = [u for u in s[kind] if u.rstrip("/").lower() not in own and stems.get(s["firm"], "#") not in urllib.parse.urlparse(u).netloc.lower()]
        if not any(s[kind] for kind in ("substack", "medium", "beehiiv", "blogs")):
            del srcs[k]
    # blogs: find their feeds once
    for s in srcs.values():
        for b in s["blogs"]:
            host = urllib.parse.urlparse(b).netloc
            d = discover.discover({"firm": s["person"], "site": f"https://{host}/", "domain": host})
            s["feeds"] += [f for f in d["feeds"] if f not in s["feeds"]]
            s["sitemaps"] += [m for m in d["sitemaps"][:1] if m not in s["sitemaps"]]
            s["home"] = f"https://{host}/"
    json.dump(srcs, open(SRC, "w"), indent=1, sort_keys=True)
    return srcs


def run(src, ws, we):
    cands = firm_content.candidates(src["firm"], src, ws, we, 200)
    pairs, pages = [], {}
    for c in cands:
        try:
            iid, pg = firm_content.fetch_page(c)
            pairs.append((iid, c))
            pages[iid] = pg
        except Exception:
            pass
    rows = firm_content.finalize(src["firm"], pairs, pages, ws, we, allow_render=False)
    for r in rows:
        r["author"] = src["person"]
        r["channel"] = "firm"
        r["subtype"] = "personal"
    return rows


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    srcs = build_sources()
    print(len(srcs), "people with personal channels", flush=True)
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    with ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(run, s, ws, we): k for k, s in srcs.items()}
        for i, fu in enumerate(as_completed(futs)):
            try:
                got = fu.result()
            except Exception as e:
                print("ERR", futs[fu], e, flush=True)
                continue
            for r in got:
                rows[r["id"]] = r
            print(f"{i+1}/{len(srcs)} {futs[fu]}: {len(got)}", flush=True)
            write_jsonl(OUT, rows.values())
    write_jsonl(OUT, rows.values())


if __name__ == "__main__":
    main()
