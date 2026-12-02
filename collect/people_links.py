"""Personal channels of member people, taken from the firm's own website (team page and partner bio pages).

For each member: render its team page(s) (from the member monitor's coverage.csv), find person cards and bio-page
links, fetch bio pages, and collect links to X, Substack, Medium, beehiiv and personal blogs. A link counts for a
person only when it sits in that person's card or on that person's bio page; links that repeat across most of a
firm's pages (the firm's own footer accounts) are dropped. Evidence = the firm page the link was found on.

Writes data/people_links.csv: firm, person, kind, handle_or_url, evidence.
Usage: python3 collect/people_links.py /path/to/NVCA_NON_MEMBER_MONITOR [--only "Firm"]
"""
import csv, os, re, sys, urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import lxml.html
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, UA, get, members

OUT = os.path.join(DATA, "people_links.csv")
KINDS = [
    ("x", re.compile(r"^https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/(?!intent|share|home|search|hashtag|i/)@?([A-Za-z0-9_]{1,15})/?(?:[?#].*)?$", re.I)),
    ("substack", re.compile(r"^https?://([a-z0-9-]+)\.substack\.com", re.I)),
    ("substack", re.compile(r"^https?://substack\.com/@([A-Za-z0-9_.-]+)", re.I)),
    ("medium", re.compile(r"^https?://(?:www\.)?medium\.com/(@[A-Za-z0-9_.-]+)", re.I)),
    ("medium", re.compile(r"^https?://([a-z0-9-]+)\.medium\.com", re.I)),
    ("beehiiv", re.compile(r"^https?://([a-z0-9-]+)\.beehiiv\.com", re.I)),
]
SKIP_HOSTS = re.compile(r"linkedin|facebook|instagram|youtube|crunchbase|angel\.co|wellfound|github|google|apple|spotify|calendly|tiktok|threads\.net|bsky|pitchbook|bloomberg|wikipedia|mailto|tel:", re.I)
BLOGWORD = re.compile(r"\b(blog|newsletter|writing|essays|substack|personal site|website)\b", re.I)


def render(urls):
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(user_agent=UA)
        for u in urls:
            try:
                pg = ctx.new_page()
                pg.goto(u, timeout=45000, wait_until="domcontentloaded")
                pg.wait_for_timeout(3000)
                for _ in range(4):  # lazy-loaded grids
                    pg.mouse.wheel(0, 4000)
                    pg.wait_for_timeout(600)
                out[u] = pg.content()
                pg.close()
            except Exception:
                pass
        b.close()
    return out


def classify_link(href):
    for kind, rx in KINDS:
        m = rx.match(href)
        if m:
            h = m.group(1)
            if kind == "x":
                return kind, h.lower()
            return kind, href.split("?")[0].rstrip("/")
    return None, None


NAMEISH = re.compile(r"^(?:Dr\.? )?[A-Z][a-zA-Z'’.-]+(?: [A-Z]\.)?(?: (?:van |de |von |da |del |di |le )?[A-Z][a-zA-Z'’-]+){1,2}$")
BADNAME = re.compile(r"\b(Team|Portfolio|About|Contact|News|Read|More|View|Learn|Our|Fund|Ventures|Capital|Partners|Insights|Careers|Privacy|Terms|Home|Blog|Podcast|Dynamism|Policy|Infrastructure|Health|Crypto|Games|Growth|Fintech|Consumer|Enterprise|Bio|Speedrun|Perennial|Press|Events|Companies|Founders|Investing|Approach|Login|Portal|Platform|Talent|Network|Program|Research|Stories|Labs)\b")


DEPTS = {"Marketing", "Operations", "Finance", "HR", "Legal", "Investing", "Engineering", "Talent", "Communications", "Policy", "Accounting", "IT", "Compliance", "Administration", "Platform", "Design", "Research", "Content", "Events", "Partner", "Partners", "Advisor", "Principal", "Associate"}


def handle_matches(handle, person):
    """An X handle that plainly belongs to the named person: contains their first or last name, or initial+last."""
    h = re.sub(r"[^a-z0-9]", "", handle.lower())
    toks = [re.sub(r"[^a-z]", "", t.lower()) for t in person.split() if len(t) > 1]
    toks = [t for t in toks if len(t) >= 3]
    if not toks:
        return False
    if any(t in h for t in toks):
        return True
    return len(toks) >= 2 and (toks[0][0] + toks[-1]) in h


def card_person(card, roster):
    """The one person a card belongs to: a roster name in it, else the one name-shaped heading in it."""
    text = card.text_content()
    ns = [n for n in roster if n in text]
    ns = [n for n in ns if not any(n != m and n in m for m in ns)]
    if len(set(ns)) == 1:
        return ns[0]
    cands = set()
    for el in card.iter():
        if not isinstance(el.tag, str):
            continue
        t = re.sub(r"\s+", " ", (el.text or "")).strip()
        if t and NAMEISH.match(t) and not BADNAME.search(t):
            cands.add(t)
    return cands.pop() if len(cands) == 1 else None


def roster_for(firm, people):
    return sorted(people.get(firm, set()), key=len, reverse=True)


def names_in(text, roster):
    return [n for n in roster if n in text]


def harvest(firm, team_urls, roster, home):
    found = []  # (person, kind, value, evidence)
    pages = render(team_urls)
    bio_links = {}
    host = urllib.parse.urlparse(home).netloc.replace("www.", "")
    for tu, h in pages.items():
        try:
            doc = lxml.html.fromstring(h)
        except Exception:
            continue
        doc.make_links_absolute(tu)
        anchors = [(a, (a.get("href") or "").strip()) for a in doc.iter("a")]
        social = [(a, h) + classify_link(h) for a, h in anchors if classify_link(h)[0]]
        social_nodes = {id(a) for a, *_ in social}
        for a, href, kind, val in social:
            card = a
            node = a.getparent()
            while node is not None:
                others = sum(1 for x in node.iter("a") if id(x) in social_nodes and x is not a
                             and classify_link((x.get("href") or "").strip())[0] == kind)
                if others:
                    break
                card, node = node, node.getparent()
            person = card_person(card, roster)
            if person:
                found.append((person, kind, val, tu))
        # bio-page links: same-site anchors whose text is a person's name
        for a, href in anchors:
            if not href or urllib.parse.urlparse(href).netloc.replace("www.", "") != host or href.rstrip("/") == tu.rstrip("/"):
                continue
            txt = re.sub(r"\s+", " ", a.text_content()).strip()
            parts = txt.split()
            if len(parts) == 3 and parts[-1] in DEPTS:
                txt = " ".join(parts[:2])
            if NAMEISH.match(txt) and not BADNAME.search(txt):
                bio_links.setdefault(txt, href)
    # bio pages: plain fetch first, render the ones that come back empty
    bio_html = {}
    for person, u in list(bio_links.items())[:120]:
        try:
            _, h = get(u, timeout=20, min_gap=0.6)
            if len(re.findall(r"<a\s", h)) > 10:
                bio_html[(person, u)] = h
        except Exception:
            pass
    missing = [(p, u) for p, u in list(bio_links.items())[:120] if (p, u) not in bio_html]
    if missing:
        rh = render([u for _, u in missing[:60]])
        for p, u in missing[:60]:
            if u in rh:
                bio_html[(p, u)] = rh[u]
    per_page = []
    for (person, u), h in bio_html.items():
        try:
            doc = lxml.html.fromstring(h)
        except Exception:
            continue
        doc.make_links_absolute(u)
        links = set()
        for a in doc.iter("a"):
            href = (a.get("href") or "").strip()
            kind, val = classify_link(href)
            if kind:
                links.add((kind, val))
            elif href.startswith("http") and not SKIP_HOSTS.search(href) and urllib.parse.urlparse(href).netloc.replace("www.", "") != host \
                    and BLOGWORD.search(a.text_content() + " " + (a.get("aria-label") or "")):
                links.add(("blog", href.split("?")[0].rstrip("/")))
        kc = Counter(k for k, _ in links)
        links = {(k, v) for k, v in links if kc[k] <= 2}
        per_page.append((person, u, links))
    # drop the firm's own accounts: anything on 30%+ of bio pages (or on 3+ team-card people) is site chrome
    cnt = Counter(l for _, _, ls in per_page for l in ls)
    n = max(1, len(per_page))
    chrome = {l for l, k in cnt.items() if k >= 3 and k >= 0.3 * n}
    tcnt = Counter((k, v) for _, k, v, _ in found)
    chrome |= {l for l, k in tcnt.items() if len({p for p, kk, vv, _ in found if (kk, vv) == l}) >= 3}
    out = [(p, k, v, e) for p, k, v, e in found if (k, v) not in chrome]
    for person, u, links in per_page:
        out += [(person, k, v, u) for k, v in links if (k, v) not in chrome]
    return out, len(bio_links), sorted(bio_links)


def main():
    repo = sys.argv[1]
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    cov = {r["firm"]: r for r in csv.DictReader(open(os.path.join(repo, "member_monitor", "snapshots", "sites", sorted(
        d for d in os.listdir(os.path.join(repo, "member_monitor", "snapshots", "sites")) if d.startswith("20"))[-1], "coverage.csv")))}
    people = defaultdict(set)
    for r in csv.DictReader(open(os.path.join(DATA, "people.csv"))):
        people[r["firm"]].add(r["person"])
    prev = list(csv.DictReader(open(OUT))) if os.path.exists(OUT) else []
    rows = {(r["firm"], r["person"], r["kind"], r["value"]): r for r in prev if not only or r["firm"] != only}
    jobs = []
    for m in members():
        if only and m["firm"] != only:
            continue
        c = cov.get(m["firm"], {})
        tus = [u.replace(" (rendered)", "").strip() for u in re.split(r"\s+(?=https?://)", c.get("team_pages", "")) if u.strip().startswith("http")]
        if tus and people.get(m["firm"]):
            jobs.append((m["firm"], tus[:2], roster_for(m["firm"], people), c.get("home") or m.get("site")))
    print(len(jobs), "firms with team pages and rosters", flush=True)
    with ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(harvest, *j): j[0] for j in jobs}
        for i, fu in enumerate(as_completed(futs)):
            firm = futs[fu]
            try:
                got, nbio, names = fu.result()
            except Exception as e:
                print("ERR", firm, e, flush=True)
                continue
            ROSTER[firm] = names
            for p, k, v, e in got:
                ok = handle_matches(v, p) if k == "x" else True
                rows.setdefault((firm, p, k, v), {"firm": firm, "person": p, "kind": k, "value": v, "evidence": e, "name_match": "yes" if ok else "no"})
            print(f"{i+1}/{len(jobs)} {firm}: bios={nbio} links={len(got)}", flush=True)
            if i % 10 == 0:
                save(rows)
    save(rows)


ROSTER = {}


def save(rows):
    rp = os.path.join(DATA, "people_harvested.csv")
    old = {} if not os.path.exists(rp) else {}
    if os.path.exists(rp):
        for r in csv.DictReader(open(rp)):
            old.setdefault(r["firm"], []).append(r["person"])
    old.update(ROSTER)
    with open(rp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["person", "firm"])
        for firm, ns in sorted(old.items()):
            for n in ns:
                w.writerow([n, firm])
    # a newsletter or blog credited to 3+ people at one firm is a shared or firm publication, not a personal one
    per = Counter((r["firm"], r["value"]) for r in rows.values() if r["kind"] != "x")
    rows = {k: r for k, r in rows.items() if r["kind"] == "x" or per[(r["firm"], r["value"])] < 3}
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["firm", "person", "kind", "value", "evidence", "name_match"])
        w.writeheader()
        for r in sorted(rows.values(), key=lambda r: (r["firm"], r["person"], r["kind"])):
            w.writerow(r)


if __name__ == "__main__":
    main()
