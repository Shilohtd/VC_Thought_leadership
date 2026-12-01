"""Find each member's publishing channels: RSS/Atom feeds, sitemaps, Substack, Medium, YouTube, podcast links.

Writes data/sources.json: {firm: {home, feeds[], sitemaps[], substack[], medium[], youtube[], podcasts[], blocked}}.
Usage: python3 collect/discover.py [--only FIRM] [--render]   (--render retries blocked homepages in headless Chrome)
"""
import json, os, re, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, get, members

OUT = os.path.join(DATA, "sources.json")
FEED_PATHS = ["/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/blog/feed", "/blog/rss.xml",
              "/blog/feed.xml", "/news/feed", "/insights/feed", "/perspectives/feed", "/feed/", "/blog/rss"]
SITEMAPS = ["/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml", "/post-sitemap.xml", "/sitemap-posts.xml"]
EXT = {
    "substack": re.compile(r"https?://([a-z0-9-]+)\.substack\.com", re.I),
    "medium": re.compile(r"https?://(?:www\.)?medium\.com/(@?[A-Za-z0-9_.-]+)", re.I),
    "youtube": re.compile(r"https?://(?:www\.)?youtube\.com/(channel/[A-Za-z0-9_-]+|@[A-Za-z0-9_.-]+|c/[A-Za-z0-9_.-]+|user/[A-Za-z0-9_.-]+)", re.I),
    "podcasts": re.compile(r"https?://(?:podcasts\.apple\.com/[^\s\"'<>]+/id\d+|open\.spotify\.com/show/[A-Za-z0-9]+)", re.I),
    "beehiiv": re.compile(r"https?://([a-z0-9-]+)\.beehiiv\.com", re.I),
}
SKIP_MEDIUM = {"@medium", "m", "p", "tag", "topics", "plans", "membership", "about", "creators", "policy", "jobs-at-medium"}


def is_feed(body):
    head = body[:2000].lower()
    return ("<rss" in head or "<feed" in head or "<rdf:rdf" in head) and "<html" not in head[:200]


def render(url):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto(url, timeout=45000, wait_until="domcontentloaded")
        pg.wait_for_timeout(4000)
        h = pg.content()
        b.close()
    return h


def discover(row, use_render=False):
    firm, site = row["firm"], (row.get("site") or "https://" + row["domain"])
    r = {"firm": firm, "home": site, "feeds": [], "sitemaps": [], "blocked": False, "error": ""}
    for k in EXT:
        r[k] = []
    h = ""
    try:
        site, h = get(site)
    except Exception as e:
        r["error"] = str(e)[:120]
        if use_render:
            try:
                h = render(site)
                r["error"] = ""
                r["rendered"] = True
            except Exception as e2:
                r["error"] += " | render: " + str(e2)[:80]
    if "Attention Required" in h[:3000] or "cf-chl" in h[:5000]:
        r["blocked"] = True
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(site))
    r["home"] = site
    for m in re.finditer(r'<link[^>]+type=["\']application/(rss|atom)\+xml["\'][^>]*>', h, re.I):
        href = re.search(r'href=["\']([^"\']+)', m.group(0))
        if href and "comments" not in href.group(1):
            r["feeds"].append(urllib.parse.urljoin(site, href.group(1)))
    for k, rx in EXT.items():
        for m in rx.finditer(h):
            v = m.group(0).rstrip("/")
            if k == "medium" and m.group(1).lower() in SKIP_MEDIUM:
                continue
            if v not in r[k]:
                r[k].append(v)
    if not r["blocked"] and not r["error"]:
        # common feed paths (also on blog subpaths that the homepage links to)
        paths = list(FEED_PATHS)
        for sec in set(re.findall(r'href=["\'](?:%s)?(/(?:blog|insights|perspectives|writing|essays|thoughts|news|articles|ideas|journal|content|library|resources)/?)["\']' % re.escape(base), h, re.I)):
            paths += [sec.rstrip("/") + "/feed", sec.rstrip("/") + "/rss.xml"]
        for p in dict.fromkeys(paths):
            if len(r["feeds"]) >= 4:
                break
            u = base + p
            if u in r["feeds"]:
                continue
            try:
                fu, body = get(u, timeout=15)
                if is_feed(body) and fu not in r["feeds"]:
                    r["feeds"].append(fu)
            except Exception:
                pass
        for p in SITEMAPS:
            try:
                fu, body = get(base + p, timeout=15)
                if "<urlset" in body[:3000] or "<sitemapindex" in body[:3000]:
                    r["sitemaps"].append(fu)
                    break
            except Exception:
                pass
        try:
            fu, body = get(base + "/robots.txt", timeout=10)
            for sm in re.findall(r"(?im)^sitemap:\s*(\S+)", body):
                if sm not in r["sitemaps"]:
                    r["sitemaps"].append(sm)
        except Exception:
            pass
    r["feeds"] = list(dict.fromkeys(r["feeds"]))
    return r


def main():
    args = sys.argv[1:]
    only = args[args.index("--only") + 1] if "--only" in args else None
    use_render = "--render" in args
    prev = json.load(open(OUT)) if os.path.exists(OUT) else {}
    rows = [m for m in members() if not only or m["firm"] == only]
    with ThreadPoolExecutor(16) as ex:
        for r in ex.map(lambda x: discover(x, use_render), rows):
            prev[r["firm"]] = r
            print(f"{r['firm'][:30]:30} feeds={len(r['feeds'])} sm={len(r['sitemaps'])} ss={len(r['substack'])} md={len(r['medium'])} yt={len(r['youtube'])} pod={len(r['podcasts'])} {'BLOCKED' if r['blocked'] else ''} {r['error'][:40]}", flush=True)
    json.dump(prev, open(OUT, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
