"""Podcasts and talks: firm-run shows, guest appearances, and firm YouTube channels.

1. Firm shows: Apple Podcasts search for shows published by the firm, plus Apple/Spotify links on the firm site.
   Episodes in the window from each show's RSS feed, with the published transcript when the feed carries one
   (<podcast:transcript>); otherwise the episode description.
2. Appearances: Apple Podcasts episode search on the firm name; episodes in the window whose title or description
   names the firm, on shows the firm does not run.
3. YouTube: each firm channel's RSS feed (latest ~15 videos, dated). Older videos can't be dated without signing in,
   so the backfill relies on podcast feeds; monthly runs pick up new videos.

Writes data/raw/podcast_items.jsonl. Usage: python3 collect/podcasts.py START END [--firms "A,B"]
"""
import json, os, re, sys, urllib.parse
from datetime import date
import feedparser
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, RAW, get, item_id, load_jsonl, members, to_date, write_jsonl
from rapidfuzz import fuzz

OUT = os.path.join(RAW, "podcast_items.jsonl")
SHOWS = os.path.join(DATA, "podcast_shows.json")
TEXTS = os.path.join(DATA, "texts")
os.makedirs(TEXTS, exist_ok=True)


def itunes(params):
    _, body = get("https://itunes.apple.com/search?" + urllib.parse.urlencode(params), min_gap=3.0)
    return json.loads(body).get("results", [])


def core(name):
    return re.sub(r"\b(ventures?|capital|partners|management|llc|lp|inc)\b", "", name, flags=re.I).strip(" ,.-") or name


def owned(show, domain):
    """A show counts as the firm's only if its feed names the firm's web domain (site link, owner email, show notes)."""
    try:
        _, body = get(show["feed"], timeout=40)
    except Exception:
        return False, ""
    dom = domain.split("/")[0].lower().replace("www.", "")
    return dom in body[:200000].lower(), body


def find_shows(firm, src, domain):
    shows = {}
    for r in itunes({"term": firm, "entity": "podcast", "limit": 25}):
        a, c = r.get("artistName", ""), r.get("collectionName", "")
        fw = re.compile(r"\b" + re.escape(firm.lower()) + r"\b")
        if fw.search(a.lower()) or (fw.search(c.lower()) and len(firm) >= 8):
            if r.get("feedUrl"):
                cand = {"name": c, "artist": a, "feed": r["feedUrl"], "via": "apple search"}
                ok, _ = owned(cand, domain)
                if ok:
                    shows[r["collectionId"]] = cand
    for link in src.get("podcasts", []):
        m = re.search(r"/id(\d+)", link)
        if m and int(m.group(1)) not in shows:
            try:
                _, body = get(f"https://itunes.apple.com/lookup?id={m.group(1)}", min_gap=3.0)
                for r in json.loads(body).get("results", []):
                    if r.get("feedUrl"):
                        shows[r["collectionId"]] = {"name": r.get("collectionName", ""), "artist": r.get("artistName", ""), "feed": r["feedUrl"], "via": "firm site"}
            except Exception:
                pass
    return shows


def transcript_text(e):
    t0 = e.get("podcast_transcript")
    for t in (t0 if isinstance(t0, list) else [t0] if t0 else []):
        url = t.get("url") if isinstance(t, dict) else None
        if not url:
            continue
        try:
            _, body = get(url, timeout=30)
        except Exception:
            continue
        if body.lstrip().startswith("{"):
            try:
                segs = json.loads(body).get("segments", [])
                return " ".join(s.get("body", "") for s in segs)
            except Exception:
                pass
        body = re.sub(r"(?m)^\d+\s*$|^\d\d:\d\d[:.\d]*\s*-->.*$|^WEBVTT.*$", "", body)
        return re.sub(r"<[^>]+>", " ", body)
    return ""


def show_episodes(firm, show, ws, we):
    out = []
    try:
        _, body = get(show["feed"], timeout=40)
    except Exception:
        return out
    f = feedparser.parse(body)
    for e in f.entries:
        d = to_date(e.get("published_parsed"))
        if not d or not (ws <= d <= we):
            continue
        link = e.get("link") or (e.enclosures[0].href if e.get("enclosures") else "")
        if not link:
            continue
        iid = item_id(link + e.get("title", ""))
        desc = re.sub(r"<[^>]+>", " ", e.get("summary", ""))
        tx = ""
        if not os.path.exists(os.path.join(TEXTS, iid + ".txt")):
            tx = transcript_text(e)
        text = (desc + "\n\n" + tx).strip()
        open(os.path.join(TEXTS, iid + ".txt"), "w").write(text)
        out.append({"id": iid, "firm": firm, "channel": "podcast", "subtype": "firm show", "show": show["name"], "url": link,
                    "date": str(d), "title": e.get("title", ""), "author": e.get("author", ""), "outlet": show["name"],
                    "words": len(text.split()), "transcript": bool(tx)})
    return out


GENERIC = re.compile(r"\b(ventures?|capital|partners|vc|fund|investments?|equity|holdings|growth)\b", re.I)


def NAME_RX(firm):
    """Firm name as a whole phrase; short or generic names also need a venture word nearby."""
    name = re.escape(re.sub(r"\s*\(.*?\)", "", firm).strip())
    if GENERIC.search(firm) and len(firm) > 8:
        return re.compile(r"\b" + name + r"\b", re.I)
    return re.compile(r"\b" + name + r"\b.{0,60}\b(venture|VC|investor|fund|partner|startup)|\b(venture|VC|investor|fund|partner)s?\b.{0,60}\b" + name + r"\b", re.I | re.S)


def appearances(firm, own_names, ws, we):
    out = []
    try:
        res = itunes({"term": firm, "entity": "podcastEpisode", "limit": 200})
    except Exception:
        return out
    for r in res:
        d = to_date(r.get("releaseDate"))
        if not d or not (ws <= d <= we) or r.get("collectionName") in own_names:
            continue
        blob = r.get("trackName", "") + " " + r.get("description", "")
        if not NAME_RX(firm).search(blob):
            continue
        link = r.get("trackViewUrl") or r.get("episodeUrl")
        iid = item_id(link)
        desc = r.get("description", "")
        open(os.path.join(TEXTS, iid + ".txt"), "w").write(desc)
        out.append({"id": iid, "firm": firm, "channel": "podcast", "subtype": "guest appearance", "show": r.get("collectionName", ""),
                    "url": link, "date": str(d), "title": r.get("trackName", ""), "author": "", "outlet": r.get("collectionName", ""),
                    "words": len(desc.split()), "transcript": False})
    return out


def youtube(firm, src, ws, we):
    out = []
    for ch in src.get("youtube", [])[:2]:
        try:
            if "/channel/" in ch:
                cid = ch.split("/channel/")[1].split("/")[0]
            else:
                _, h = get(ch, timeout=20)
                m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', h)
                if not m:
                    continue
                cid = m.group(1)
            _, body = get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=20)
        except Exception:
            continue
        for e in feedparser.parse(body).entries:
            d = to_date(e.get("published_parsed"))
            if not d or not (ws <= d <= we):
                continue
            iid = item_id(e.link)
            desc = e.get("summary", "") or (e.get("media_description") or "")
            open(os.path.join(TEXTS, iid + ".txt"), "w").write(desc)
            out.append({"id": iid, "firm": firm, "channel": "podcast", "subtype": "video", "show": e.get("author", ""), "url": e.link,
                        "date": str(d), "title": e.get("title", ""), "author": "", "outlet": "YouTube", "words": len(desc.split()), "transcript": False})
    return out


def main():
    ws, we = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
    only = set(sys.argv[sys.argv.index("--firms") + 1].split(",")) if "--firms" in sys.argv else None
    sources = json.load(open(os.path.join(DATA, "sources.json")))
    shows_all = json.load(open(SHOWS)) if os.path.exists(SHOWS) else {}
    rows = {r["id"]: r for r in load_jsonl(OUT)}
    for i, m in enumerate(x for x in members() if not only or x["firm"] in only):
        firm, src = m["firm"], sources.get(m["firm"], {})
        try:
            shows = find_shows(firm, src, m["domain"])
        except Exception as e:
            print("ERR shows", firm, e, flush=True)
            shows = {}
        shows_all[firm] = {str(k): v for k, v in shows.items()}
        got = []
        for s in shows.values():
            got += show_episodes(firm, s, ws, we)
        got += appearances(firm, {s["name"] for s in shows.values()}, ws, we)
        got += youtube(firm, src, ws, we)
        for r in got:
            rows.setdefault(r["id"], r)
        print(f"{i+1} {firm}: shows={len(shows)} items={len(got)}", flush=True)
        if i % 20 == 0:
            write_jsonl(OUT, rows.values())
            json.dump(shows_all, open(SHOWS, "w"), indent=1)
    write_jsonl(OUT, rows.values())
    json.dump(shows_all, open(SHOWS, "w"), indent=1)


if __name__ == "__main__":
    main()
