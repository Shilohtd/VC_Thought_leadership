"""Shared helpers: HTTP with polite defaults, text extraction, item ids, JSONL storage."""
import csv, gzip, hashlib, json, os, re, threading, time, urllib.parse, urllib.request
from datetime import date, datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
RAW = os.path.join(DATA, "raw")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
SINCE = date(2025, 1, 1)

_host_locks, _host_last = {}, {}
_glock = threading.Lock()


def get(url, timeout=25, min_gap=1.0, binary=False, headers=None, lane=""):
    """GET with a per-host minimum gap between requests. Returns (final_url, body) or raises."""
    host = urllib.parse.urlparse(url).netloc + lane
    with _glock:
        lock = _host_locks.setdefault(host, threading.Lock())
    with lock:
        wait = _host_last.get(host, 0) + min_gap - time.time()
        if wait > 0:
            time.sleep(wait)
        h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
        h.update(headers or {})
        req = urllib.request.Request(url, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                final = r.geturl()
        finally:
            _host_last[host] = time.time()
    return final, (body if binary else body.decode("utf-8", "ignore"))


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def item_id(url):
    u = urllib.parse.urlparse(url)
    key = (u.netloc.replace("www.", "") + u.path.rstrip("/")).lower()
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def to_date(v):
    """Parse many date shapes to a date, or None."""
    if not v:
        return None
    if isinstance(v, date):
        return v if not isinstance(v, datetime) else v.date()
    if isinstance(v, (tuple, time.struct_time)):
        try:
            return date(v[0], v[1], v[2])
        except Exception:
            return None
    s = str(v).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(s).date()
    except Exception:
        pass
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%B %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def extract(html_text, url=None):
    """Main text, title, author, date from an article page."""
    import trafilatura
    out = {"text": "", "title": "", "author": "", "date": None}
    try:
        res = trafilatura.bare_extraction(html_text, url=url, include_comments=False, with_metadata=True, date_extraction_params={"original_date": True, "extensive_search": False})
    except Exception:
        res = None
    if res:
        d = res if isinstance(res, dict) else res.as_dict()
        out["text"] = (d.get("text") or "").strip()
        out["title"] = (d.get("title") or "").strip()
        out["author"] = (d.get("author") or "").strip()
        out["date"] = to_date(d.get("date"))
    out["date_meta"] = meta_date(html_text, url)
    return out


def meta_date(h, url=None):
    """Publication date from explicit markup only: article:published_time, JSON-LD datePublished,
    itemprop datePublished, a <time datetime> inside the article header, or a /YYYY/MM/DD/ URL. Never guessed."""
    pats = [r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)', r'content=["\']([^"\']+)["\'][^>]*property=["\']article:published_time',
            r'"datePublished"\s*:\s*"([^"]+)"', r'itemprop=["\']datePublished["\'][^>]*(?:content|datetime)=["\']([^"\']+)',
            r'name=["\'](?:date|publish[-_]?date|pubdate|parsely-pub-date|sailthru.date)["\'][^>]*content=["\']([^"\']+)']
    for p in pats:
        m = re.search(p, h or "", re.I)
        if m and to_date(m.group(1)):
            return str(to_date(m.group(1)))
    if url:
        m = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url)
        if m:
            return f"{m[1]}-{m[2]}-{m[3]}"
    return None


def skipped():
    """Members left out of the tracker (config/skip_firms.csv): no site or LinkedIn page to anchor them, name collides with others."""
    p = os.path.join(ROOT, "config", "skip_firms.csv")
    return {r["firm"] for r in csv.DictReader(open(p, newline=""))} if os.path.exists(p) else set()


def members():
    skip = skipped()
    with open(os.path.join(DATA, "members.csv"), newline="") as f:
        return [r for r in csv.DictReader(f) if r["firm"] not in skip]


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, path)


def append_jsonl(path, row, lock=threading.Lock()):
    with lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
