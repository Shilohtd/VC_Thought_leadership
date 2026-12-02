"""Firm-published writing: blog posts, essays, memos, newsletters (own site feeds and sitemaps, Substack, Medium, beehiiv).

Reads data/sources.json (from discover.py). For each firm, gathers candidate post URLs dated in the window,
fetches each page, extracts the main text, and writes data/raw/firm_items.jsonl. Pages already fetched are cached
in data/raw/pages/<id>.json (text kept so classification can rerun without refetching).

Usage: python3 collect/firm_content.py START END [--firms "A,B"] [--max-per-firm 250]
"""
import json, os, re, sys, urllib.parse, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import feedparser
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, UA, extract, get, item_id, load_jsonl, to_date, write_jsonl

OUT = os.path.join(RAW, "firm_items.jsonl")
PAGES = os.path.join(RAW, "pages")
TEXTS = os.path.join(DATA, "texts")
os.makedirs(TEXTS, exist_ok=True)
RENDER = "--no-render" not in sys.argv
import csv as _csv
CORP = {r["firm"]: re.compile(r["keep_pattern"], re.I) for r in _csv.DictReader(open(os.path.join(os.path.dirname(DATA), "config", "corporate.csv")))}
POSTY = re.compile(r"/(blog|post|posts|insights?|perspectives?|writing|essays?|thoughts|news|articles?|ideas|journal|content|library|resources|memos?|letters?|notes|research|reports?|podcasts?|episodes?|stories|views|thinking|newsletter|p)/[^/]+", re.I)
NOTPOST = re.compile(r"/(team|people|portfolio|companies|company|jobs|careers|tag|tags|category|categories|author|authors|page|wp-content|feed|search|privacy|terms|legal|contact|events?)(/|$)", re.I)


def sitemap_urls(url, ws, depth=0):
    """URLs from a sitemap (following indexes) with lastmod >= ws or no lastmod."""
    out = []
    try:
        _, body = get(url, timeout=20)
        root = ET.fromstring(body.encode("utf-8", "ignore").strip())
    except Exception:
        return out
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    if root.tag.endswith("sitemapindex"):
        for sm in root.findall(f"{ns}sitemap"):
            loc = (sm.findtext(f"{ns}loc") or "").strip()
            lm = to_date(sm.findtext(f"{ns}lastmod"))
            skip = re.search(r"(page|portfolio|team|compan|categor|tag|author|people|job)", loc, re.I)
            if loc and depth < 2 and not skip and (lm is None or lm >= ws):
                out += sitemap_urls(loc, ws, depth + 1)
    else:
        for u in root.findall(f"{ns}url"):
            loc = (u.findtext(f"{ns}loc") or "").strip()
            lm = to_date(u.findtext(f"{ns}lastmod"))
            if loc and (lm is None or lm >= ws):
                out.append((loc, lm))
    return out


def feed_entries(url, ws, max_pages=15):
    """Entries from an RSS/Atom feed, following WordPress ?paged=N while entries stay in the window."""
    out, seen = [], set()
    for p in range(1, max_pages + 1):
        u = url if p == 1 else url + ("&" if "?" in url else "?") + f"paged={p}"
        try:
            _, body = get(u, timeout=20)
        except Exception:
            break
        f = feedparser.parse(body)
        new = [e for e in f.entries if e.get("link") and e.link not in seen]
        if not new:
            break
        oldest = None
        for e in new:
            seen.add(e.link)
            d = to_date(e.get("published_parsed") or e.get("updated_parsed"))
            oldest = d if oldest is None or (d and d < oldest) else oldest
            if d is None or d >= ws:
                content = ""
                if e.get("content"):
                    content = e.content[0].get("value", "")
                out.append({"url": e.link, "date": d, "title": e.get("title", ""), "author": e.get("author", ""), "feed_html": content})
        if oldest is None or oldest < ws:
            break
    return out


def substack_entries(base, ws):
    """Substack archive API (cursor-paged, max limit 20). Handles the older list-shaped response too."""
    out, cursor = [], None
    host = base.split("//")[1].split("/")[0]
    for _ in range(60):
        q = "sort=new&limit=20" + (f"&cursor={cursor}" if cursor else "")
        try:
            _, body = get(f"https://{host}/api/v1/archive?{q}", timeout=20)
            d = json.loads(body)
        except Exception:
            break
        posts = d.get("posts", []) if isinstance(d, dict) else d
        if not posts:
            break
        for p in posts:
            pd = to_date(p.get("post_date"))
            if pd and pd >= ws:
                auth = ", ".join(b.get("name", "") for b in p.get("publishedBylines", []) or [])
                out.append({"url": p.get("canonical_url"), "date": pd, "title": p.get("title", ""), "author": auth, "feed_html": "", "subtitle": p.get("subtitle") or ""})
        last = to_date(posts[-1].get("post_date"))
        cursor = d.get("nextCursor") if isinstance(d, dict) else None
        if not cursor or (last and last < ws):
            break
    return out


def candidates(firm, src, ws, we, cap):
    cands = {}
    for f in src.get("feeds", []):
        for e in feed_entries(f, ws):
            cands.setdefault(e["url"], e)
    for s in src.get("substack", []):
        for e in substack_entries(s, ws):
            cands.setdefault(e["url"], e)
    for m in src.get("medium", []):
        host = urllib.parse.urlparse(m).netloc
        feed = f"https://{host}/feed" if host.endswith(".medium.com") and host != "medium.com" else \
            "https://medium.com/feed/" + m.rstrip("/").split("medium.com/")[-1]
        for e in feed_entries(feed, ws, max_pages=1):
            cands.setdefault(e["url"].split("?")[0], e)
    for b in src.get("beehiiv", []):
        for e in feed_entries(b.rstrip("/") + "/feed", ws, max_pages=1):
            cands.setdefault(e["url"], e)
    dated = [c["date"] for c in cands.values() if c.get("date")]
    reaches_back = dated and min(dated) <= date.fromordinal(ws.toordinal() + 45)
    if len(cands) < 5 or not reaches_back:
        # sitemaps when feeds gave little or don't reach back to the window start
        home_host = urllib.parse.urlparse(src.get("home", "")).netloc.replace("www.", "")
        sm_urls = []
        for sm in src.get("sitemaps", [])[:2]:
            sm_urls += sitemap_urls(sm, ws)
        from collections import Counter
        def sec(u):
            parts = [x for x in urllib.parse.urlparse(u).path.split("/") if x]
            return parts[0].lower() if len(parts) >= 2 else None
        same = [(u, lm) for u, lm in sm_urls if urllib.parse.urlparse(u).netloc.replace("www.", "") == home_host
                and not NOTPOST.search(urllib.parse.urlparse(u).path)]
        secs = Counter(sec(u) for u, _ in same)
        ok_secs = {k for k, n in secs.items() if k and n >= 3 and not NOTPOST.search("/" + k + "/")}
        posty = [(u, lm) for u, lm in same if sec(u) in ok_secs or POSTY.search(urllib.parse.urlparse(u).path)]
        posty.sort(key=lambda x: str(x[1] or ""), reverse=True)
        for u, lm in posty[:cap]:
            if u in cands or u.rstrip("/") in cands or u + "/" in cands:
                continue
            cands.setdefault(u, {"url": u, "date": None, "lastmod": lm, "title": "", "author": "", "feed_html": ""})
    out = []
    for c in cands.values():
        if c["date"] and not (ws <= c["date"] <= we):
            continue
        out.append(c)
    return out[:cap]


def fetch_page(c):
    """Fetch and extract one page; cached in data/raw/pages/<id>.json."""
    iid = item_id(c["url"])
    cache = os.path.join(PAGES, iid + ".json")
    if os.path.exists(cache):
        pg = json.load(open(cache))
        if pg.get("v") == 2 or c.get("date"):
            return iid, pg
    pg = {"url": c["url"], "text": "", "title": "", "author": "", "date": None, "date_meta": None, "error": "", "rendered": False, "v": 2}
    try:
        final, h = get(c["url"], timeout=25, min_gap=0.5)
        ex = extract(h, final)
        pg.update(ex)
        pg["url"] = final
        pg["date"] = str(ex["date"]) if ex["date"] else None
        pg["date_meta"] = ex.get("date_meta")
    except Exception as e:
        pg["error"] = str(e)[:100]
    if len(pg["text"].split()) < 120 and c.get("feed_html"):
        ex = extract("<html><body><article>" + c["feed_html"] + "</article></body></html>")
        if len(ex["text"].split()) > len(pg["text"].split()):
            pg["text"] = ex["text"]
    os.makedirs(PAGES, exist_ok=True)
    json.dump(pg, open(cache, "w"), ensure_ascii=False)
    return iid, pg


def boilerplate(pages):
    """Paragraphs repeated across a firm's pages (disclaimers, footers, nav)."""
    from collections import Counter
    cnt = Counter()
    for pg in pages:
        cnt.update(set(p.strip() for p in (pg.get("text") or "").split("\n") if len(p.strip()) > 30))
    n = len(pages)
    return {p for p, k in cnt.items() if k >= 3 and k >= 0.2 * n}


def clean_text(pg, bp):
    return "\n".join(p for p in (pg.get("text") or "").split("\n") if p.strip() not in bp).strip()


def render_pages(urls):
    """Render script-built pages in headless Chrome; returns {url: html}."""
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(user_agent=UA)
        for u in urls:
            try:
                pg = ctx.new_page()
                pg.goto(u, timeout=40000, wait_until="domcontentloaded")
                pg.wait_for_timeout(2500)
                out[u] = pg.content()
                pg.close()
            except Exception:
                pass
        b.close()
    return out


def finalize(firm, cands, pages, ws, we, allow_render=True):
    bp = boilerplate(list(pages.values()))
    thin = [(iid, c) for iid, c in cands if len(clean_text(pages[iid], bp).split()) < 120 and not pages[iid].get("rendered")]
    if thin and allow_render and len(thin) >= 0.5 * len(cands):
        thin = thin[:30]
        html_by_url = render_pages([c["url"] for _, c in thin])
        for iid, c in thin:
            h = html_by_url.get(c["url"])
            pg = pages[iid]
            pg["rendered"] = True
            if h:
                ex = extract(h, c["url"])
                if len(ex["text"].split()) > len(pg.get("text", "").split()):
                    pg["text"], pg["title"] = ex["text"], ex["title"] or pg.get("title", "")
                    pg["author"] = ex["author"] or pg.get("author", "")
                    pg["date"] = str(ex["date"]) if ex["date"] else pg.get("date")
                    pg["date_meta"] = ex.get("date_meta") or pg.get("date_meta")
            json.dump(pg, open(os.path.join(PAGES, iid + ".json"), "w"), ensure_ascii=False)
        bp = boilerplate(list(pages.values()))
    from collections import Counter
    # bulk dates (a site migration stamps hundreds of posts with one day) are not publication dates
    md = Counter(pages[iid].get("date_meta") for iid, c in cands if not c.get("date") and pages[iid].get("date_meta"))
    bulk = {d for d, n in md.items() if n >= 10}
    out, seen_text = [], set()
    for iid, c in cands:
        if not c.get("date") and pages[iid].get("date_meta") in bulk:
            continue
        pg = pages[iid]
        d = c.get("date") or to_date(pg.get("date_meta"))
        if d is None or not (ws <= d <= we):
            continue
        last = [x for x in urllib.parse.urlparse(pg.get("url") or c["url"]).path.split("/") if x]
        if not c.get("date") and (not last or "-" not in last[-1]):
            continue  # section and listing pages, not posts
        text = clean_text(pg, bp)
        if CORP.get(firm) and not CORP[firm].search((c.get("title") or "") + " " + text):
            continue  # corporate parent site: keep only venture-arm content
        if len(text.split()) < 120:
            continue
        sig = text[:400]
        if sig in seen_text:
            continue
        seen_text.add(sig)
        open(os.path.join(TEXTS, iid + ".txt"), "w").write(text)
        out.append({"id": iid, "firm": firm, "channel": "firm", "url": pg.get("url") or c["url"], "date": str(d),
                    "title": (c.get("title") or pg.get("title") or "").strip(), "author": (c.get("author") or pg.get("author") or "").strip(),
                    "outlet": urllib.parse.urlparse(c["url"]).netloc.replace("www.", ""), "words": len(text.split())})
    return out


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    cap = int(sys.argv[sys.argv.index("--max-per-firm") + 1]) if "--max-per-firm" in sys.argv else 250
    only = set(sys.argv[sys.argv.index("--firms") + 1].split(",")) if "--firms" in sys.argv else None
    sources = json.load(open(os.path.join(DATA, "sources.json")))
    rows = {r["id"]: r for r in load_jsonl(OUT)}

    def do_firm(firm):
        src = sources[firm]
        got = []
        try:
            cs = candidates(firm, src, ws, we, cap * 4 if firm in top else cap)
        except Exception as e:
            print("ERR cand", firm, e, flush=True)
            return firm, 0, got
        pairs, pages = [], {}
        for c in cs:
            try:
                iid, pg = fetch_page(c)
                pairs.append((iid, c)); pages[iid] = pg
            except Exception:
                pass
        try:
            got = finalize(firm, pairs, pages, ws, we, allow_render=RENDER)
        except Exception as e:
            print("ERR finalize", firm, e, flush=True)
        return firm, len(cs), got

    firms = [f for f in sources if not only or f in only]
    sizes = {m["firm"]: m.get("top25") == "Y" for m in __import__("common").members()}
    firms.sort(key=lambda f: not sizes.get(f))  # big publishers first so the long ones overlap
    top = {m["firm"] for m in __import__("common").members() if m.get("top25") == "Y"}
    from concurrent.futures import as_completed
    done_firms = {r["firm"] for r in rows.values()}
    with ThreadPoolExecutor(14) as ex:
        futs = [ex.submit(do_firm, f) for f in firms]
        for i, fu in enumerate(as_completed(futs)):
            firm, nc, got = fu.result()
            for r in got:
                rows[r["id"]] = r
            print(f"{i+1}/{len(firms)} {firm}: candidates={nc} kept={len(got)}", flush=True)
            if i % 25 == 0:
                write_jsonl(OUT, rows.values())
    write_jsonl(OUT, rows.values())


if __name__ == "__main__":
    main()
