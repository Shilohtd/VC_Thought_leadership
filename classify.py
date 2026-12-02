"""Merge raw items into data/corpus.jsonl and categorize them.

For every item: kind (what it is), voice (is the member speaking, or being written about), topics, NVCA policy issues
touched, people, a short key line, market-call sentences, pickup count, and the highlight flags.
Stance against NVCA positions comes from data/reviews.jsonl, which holds judgments made by reading the item
(see RUNBOOK.md step 5); classify.py writes data/review_queue.jsonl with the items that still need one.

Usage: python3 classify.py
"""
import json, math, os, re, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "collect"))
from common import DATA, RAW, load_jsonl, members, write_jsonl, skipped

POS = json.load(open(os.path.join(os.path.dirname(__file__), "config", "nvca_positions.json")))
ISSUES = [(i, [re.compile(p, re.I) for p in i["patterns"]]) for i in POS["issues"]]
CALLS = [re.compile(p, re.I) for p in POS["market_call_patterns"]]
TEXTS = os.path.join(DATA, "texts")
NOSTANCE = {"tariffs", "crypto", "defense", "accredited"}  # NVCA states no position: tag as policy-relevant, no stance

TOPICS = {
    "AI": r"\b(AI|artificial intelligence|LLMs?|foundation models?|agents?|agentic|generative|GPUs?|inference|OpenAI|Anthropic)\b",
    "Fintech": r"\b(fintech|payments?|banking|lending|insurtech|stablecoins?|neobank|wealth management)\b",
    "Healthcare and bio": r"\b(health ?care|biotech|therapeutics|drug|clinical|FDA|patients?|medtech|life sciences|biology)\b",
    "Climate and energy": r"\b(climate|energy|nuclear|fusion|solar|battery|batteries|grid|decarboni[sz]|carbon|power demand)\b",
    "Defense and national security": r"\b(defen[cs]e|national security|Pentagon|DoD|military|dual[- ]use|drones?|China)\b",
    "Crypto and web3": r"\b(crypto|blockchain|web3|bitcoin|ethereum|stablecoins?|tokens?|DeFi)\b",
    "Enterprise software": r"\b(SaaS|enterprise software|cloud|cybersecurity|security|devtools|developer|infrastructure software|data platform)\b",
    "Consumer": r"\b(consumer|e-?commerce|retail|social media|creator|gaming|games)\b",
    "Hardware and robotics": r"\b(robot(s|ics)?|hardware|semiconductors?|chips?|manufacturing|space|satellites?|autonomous)\b",
    "Venture market": r"\b(fundrais(e|ing)|LPs?|limited partners|dry powder|valuations?|down rounds?|exits?|IPOs?|secondar(y|ies)|liquidity|DPI|venture (market|industry|returns|capital (is|has))|mega[- ]rounds?)\b",
    "Building companies": r"\b(founders?|hiring|go-to-market|product-market fit|pricing|board|culture|leadership|playbook|scale|scaling)\b",
    "Policy and regulation": r"\b(regulat(ion|ory|ors)|Congress|legislation|bill|policy|SEC|FTC|White House|administration|tariffs?|tax)\b",
}
TOPICS = {k: re.compile(v) for k, v in TOPICS.items()}

PORTFOLIO = re.compile(r"^(partnering with|our (investment|partnership) in|investing in|why we invested|welcom(e|ing)|announcing our|(we'?re|we are) (excited|thrilled|proud)|congratulations|introducing)|\b(raises|raised|closes|secures|lands|announces) \$?[\d.]+ ?(m|mm|b|million|billion)\b|\bseries [a-f]\b|\bseed round\b|\b(leads|led|co-leads) .{0,40}(round|financing)|\bacquired by\b|\bjoins .{0,30}(portfolio|board|team)\b", re.I)
FIRMNEWS = re.compile(r"\b(fund [ivx\d]+|new fund|closes? .{0,30}fund|final close|promot(es|ed|ion)|joins? (as|the firm)|names? .{0,30}(partner|managing director)|hires?|appoint(s|ed))\b", re.I)
NEWSY = re.compile(r"\b(acquires?|acquired|acquisition of|announces?|announcing|announced|selects|pricing of|secures?|invests? in|behind the investment|awards?|recogni[sz]es|recogni[sz]ed|named to|appoints?|launch(es|ed)?|plans \$|grants?|raises|closes|expands|partners with|completes|initial public offering|listed on|update:|monthly update|newsletter:|press release|welcomes|congratulat)", re.I)
XPROMO = re.compile(r"\b(join us|register (now|here|today)|sign up|tickets?|RSVP|we'?re hiring|now hiring|job opening|apply (now|here|today)|tune in|live (now|today|at)|today at \d|this week at|see you (at|in)|come (by|say hi)|booth|panel(ist)?s? (today|tomorrow|at)|day \d of|new episode|listen (now|here)|out now|link in|congrat(s|ulations)|welcome (to|our)|thrilled to (welcome|announce|share)|excited to (welcome|announce|share)|proud to (welcome|announce|back|partner)|announcing|just announced|raised \$|raises \$|series [a-f]\b|seed round|led (the|their|its)|leading (the|their|its) (round|seed|series))", re.I)
# LinkedIn: firm pages are mostly promotion. A post is thought leadership only if the firm's or person's own words
# run to 50+ words and it is not an event plug, hiring post, deal or people announcement, award, or pointer to a link.
LIPROMO = re.compile(r"\b(will (speak|be speaking|join|be joining|moderate|present|host)|speaking at|sat down with|joined .{0,40}(podcast|panel|stage|show)|"
                     r"(tonight|tomorrow|next (week|month|monday|tuesday|wednesday|thursday|friday)|this (morning|evening|thursday|friday|week))[,:]? .{0,20}(join|we|our)|"
                     r"happy hour|webinar|fireside|save the date|(annual|investor|ceo|founder|portfolio) (summit|day|meeting|conference|retreat|dinner)|"
                     r"applications? (are |is )?(open|close|due)|apply by|open roles?|is hiring|are hiring|hiring (a|an|for)|job board|talent network|"
                     r"(delighted|pleased|happy|thrilled|excited|proud|honored|grateful|humbled) to|great to (see|host|be|have|join)|what a (week|night|day|year)|"
                     r"leaving .{0,30}(energized|inspired)|thank you to|thanks to (everyone|all)|shout ?out|kudos|well deserved|"
                     r"portfolio (profile|spotlight|news|company)|in this edition|(report|list|issue|episode|video|recap) is (now )?(live|out|available|here)|"
                     r"is live\b|now available|read (more|the full|it here)|learn more|check (it )?out|full (story|piece|post|article|episode|interview) (here|below|in)|link (below|in)|"
                     r"named (to|a|one of)|recogni[sz]ed (as|by|on)|ranked|award|"
                     r"(joins|joined|joining) (us|the (firm|team|board))|promot(ed|ion)|new (partner|principal|hire)|"
                     r"(invest(ed|ing|ment) in|backing|backed|led|co-led|leading) .{0,60}(round|seed|series|financing)|\$\d[\d.,]* ?(m|mm|b|bn|million|billion)\b.{0,40}(round|raise|funding|financing|series|seed)|"
                     r"looking for (a|an) .{0,40}(to join|investor|associate|analyst|principal|partner)|join our team|we'?ve moved|"
                     r"(history|heritage|pride|awareness) month|a time to (recognize|celebrate|honor)|co-?host(ed|ing)?|we (recently |just )?hosted|"
                     r"had (the|a) (best|great|wonderful|fantastic) time|our latest (digest|newsletter|roundup)|monthly (digest|newsletter|roundup)|"
                     r"ipo|acquir(ed|es|ing)|acquisition|fda (approval|clearance)|phase [123i]+\b|first patient)", re.I)
LIJUNK = re.compile(r"https?://\S+|#\w+|[^\w\s.,;:!?'\"“”’%$()\-/&]", re.U)


def li_words(text):
    """The poster's own words: nothing after a repost marker, no links, hashtags or emoji."""
    own = text.split("[Reposted from")[0]
    return LIJUNK.sub(" ", own).split()


OPED = re.compile(r"^(opinion|op-ed|commentary|guest (column|essay|post)|column|perspective|viewpoint)\b|\b(op-ed|opinion)\s*[|:]", re.I)
OPED_URL = re.compile(r"/(opinion|opinions|commentary|op-?ed|perspectives?|contributors?|guest-column|views)/", re.I)
QUOTEY = re.compile(r"\b(says|said|warns?|argues?|thinks|believes|predicts?|calls for|urges?|on why|explains|talks|interview|Q&A|podcast|told|according to|sees|bets?|wants|slams|criticizes|praises|defends|pushes)\b", re.I)
NAME = r"([A-Z][a-z]+(?:[- ][A-Z][a-zA-Z'’-]+){1,2})"


def firm_rx(firm):
    name = re.sub(r"\s*\(.*?\)", "", firm).strip()
    return re.compile(r"(?<![\w$])" + re.escape(name) + r"(?!\w)")


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", re.sub(r"\s+", " ", text)) if 30 < len(s.strip()) < 600]


def clip(s, n=30):
    w = s.split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


def text_of(item):
    p = os.path.join(TEXTS, item["id"] + ".txt")
    return open(p).read() if os.path.exists(p) else ""


def people_in(item, firm):
    ppl = []
    for a in re.split(r",| and |&", item.get("author") or ""):
        a = a.strip()
        if 4 < len(a) < 40 and re.match(r"^[A-Z][\w.'’-]+( [A-Z][\w.'’-]+){1,3}$", a) and not re.search(r"(Ventures|Capital|Partners|Team|Staff|Admin|Editor)", a):
            ppl.append(a)
    name = re.escape(re.sub(r"\s*\(.*?\)", "", firm).strip())
    blob = item.get("title", "") + " " + item.get("snippet", "")
    roster = {n for n, _ in PEOPLE_BY_FIRM.get(firm, ())}
    for n in roster:
        if n in blob:
            ppl.append(n)
    return list(dict.fromkeys(p for p in ppl if len(p.split()) <= 4))


def load_people():
    import csv
    p = os.path.join(DATA, "people.csv")
    if not os.path.exists(p):
        return {}
    out = defaultdict(set)
    for r in csv.DictReader(open(p)):
        n = r["person"]
        if any(t.isupper() and len(t) > 1 for t in n.split()):
            continue
        out[n].add(r["firm"])
    return out


SAYS = r"(?:says|said|warns?|argues?|thinks|believes|predicts?|sees|explains|calls|urges?|wants|bets?|on why|on how|talks|told|writes|weighs in)"


def person_voice(title, firms, people):
    """Names of the item's member people who are the speaker in a headline."""
    hits = []
    for f in firms:
        fn = re.escape(re.sub(r"\s*\(.*?\)", "", f).strip())
        for name, pf in PEOPLE_BY_FIRM.get(f, ()):
            if name not in title:
                continue
            n = re.escape(name)
            if re.search(r"^" + n + r"\s*[:|]", title) or re.search(n + r"\s+" + SAYS + r"\b", title) or \
               re.search(fn + r"[’']s?\s+(?:[\w-]+\s+){0,3}" + n, title, re.I) or re.search(n + r",?\s+(?:of|at|from)\s+" + fn, title, re.I) or \
               re.search(r"(?:interview|Q&A|podcast|conversation|in conversation)\b.{0,40}" + n, title, re.I):
                hits.append(name)
    return list(dict.fromkeys(hits))


PEOPLE = load_people()
PEOPLE_BY_FIRM = defaultdict(list)
for _n, _fs in PEOPLE.items():
    for _f in _fs:
        PEOPLE_BY_FIRM[_f].append((_n, _f))


def main():
    tier = {m["firm"]: ("Top 25%" if m.get("top25") == "Y" else "Other") for m in members()}
    raw = []
    for f in ("firm_items", "person_items", "press_items", "podcast_items", "policy_items", "policy_federal_regs_items", "policy_federal_hearings_items", "x_items", "linkedin_items", "linkedin_people_items"):
        raw += load_jsonl(os.path.join(RAW, f + ".jsonl"))
    skip = skipped()
    raw = [r for r in raw if r.get("firm") not in skip]
    reviews = {r["id"]: r for r in load_jsonl(os.path.join(DATA, "reviews.jsonl"))}
    pk_path = os.path.join(RAW, "pickup.json")
    pickups = json.load(open(pk_path)) if os.path.exists(pk_path) else {}

    # merge: one row per item id; a press article naming several members lists them all
    by_id = {}
    for r in raw:
        if r["id"] in by_id:
            by_id[r["id"]]["firms"] = sorted(set(by_id[r["id"]]["firms"]) | {r["firm"]})
            continue
        r = dict(r)
        r["firms"] = [r.pop("firm")]
        by_id[r["id"]] = r

    # press pickup: how many distinct outlets ran a near-identical headline (same story) in the window
    def norm(t):
        return " ".join(sorted(set(w for w in re.findall(r"[a-z0-9$]+", t.lower()) if len(w) > 3)))
    story = defaultdict(set)
    for r in by_id.values():
        if r["channel"] == "press":
            story[norm(r["title"])[:120]].add(r.get("outlet", ""))

    import csv
    corp = {x["firm"]: re.compile(x["keep_pattern"], re.I) for x in csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "corporate.csv")))}
    pnames = {x["firm"]: re.compile(x["required"]) for x in csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "policy_names.csv")))}
    out, queue = [], []
    for r in by_id.values():
        if r["channel"] == "policy":
            f0, who = r["firms"][0], (r.get("author", "") + " " + r.get("title", ""))
            if f0 in pnames and not pnames[f0].search(who):
                continue  # namesake (a person or company sharing the name)
            if corp.get(f0) and not corp[f0].search(who):
                continue  # the corporate parent, not its venture arm
        if r["channel"] == "podcast" and r.get("subtype") in ("firm show", "video") and corp.get(r["firms"][0]) and \
                not corp[r["firms"][0]].search(r.get("show", "") + " " + r.get("title", "")):
            continue  # shows that merely mention a corporate parent are not its venture arm's
        firm = r["firms"][0]
        if r["channel"] == "policy" and r.get("title", "").startswith("Comment on S7"):
            r["title"] = re.sub(r"^Comment on (S7-[\w-]+): \w+\.? \d+, \d{4} S7-[\w-]+ ", r"SEC \1: ", r["title"])
        text = text_of(r)
        blob = " ".join([r.get("title", ""), r.get("snippet", ""), text])
        title = r.get("title", "")

        # kind and voice
        if r["channel"] == "firm":
            kind = "Portfolio announcement" if PORTFOLIO.search(title) else ("Firm or portfolio news" if (FIRMNEWS.search(title) or NEWSY.search(title)) else "Essay or insight")
            voice = "Member"
        elif r["channel"] == "podcast":
            kind = {"firm show": "Firm podcast", "guest appearance": "Podcast appearance", "video": "Video"}.get(r.get("subtype"), "Podcast")
            voice = "Member" if r.get("subtype") != "guest appearance" else ("Member" if QUOTEY.search(title) or any(firm_rx(f).search(title) for f in r["firms"]) else "About member")
        elif r["channel"] == "policy":
            kind = r.get("subtype", "Policy record")
            voice = "Member"
        elif r["channel"] == "linkedin":
            kind, voice = ("LinkedIn repost" if "repost" in (r.get("subtype") or "") else "LinkedIn post"), "Member"
            own = text.split("[Reposted from")[0]
            if kind == "LinkedIn post" and (len(li_words(text)) < 50 or PORTFOLIO.search(own[:300]) or NEWSY.search(own[:200])
                                            or XPROMO.search(own[:600]) or LIPROMO.search(own[:600])):
                kind = "Firm or portfolio news"
            title = " ".join(LIJUNK.sub(" ", title).split()) or title
        elif r["channel"] == "x":
            voice = "Member"
            kind = "Firm or portfolio news" if (PORTFOLIO.search(text[:300]) or NEWSY.search(text[:200]) or XPROMO.search(text[:400])) else \
                ("Short post on X" if len(text.split()) < 25 else "Post on X")
        else:
            pv = person_voice(title, r["firms"], PEOPLE)
            fdom = {m["firm"]: m["domain"].split("/")[0].replace("www.", "") for m in members()}
            if any(fdom.get(f) and fdom[f] in (r.get("outlet_url") or "") for f in r["firms"]):
                continue  # the firm's own site via Google News: already collected as firm content
            if pv:
                kind, voice = ("Op-ed or column" if OPED.search(title) else "Quote or interview"), "Member"
            elif OPED.search(title) or OPED_URL.search(r.get("url", "") or ""):
                kind, voice = "Op-ed or column", "Member" if people_in(r, firm) else "About member"
            elif QUOTEY.search(title) and any(firm_rx(f).search(title) for f in r["firms"]):
                kind, voice = "Quote or interview", "Member"
            elif PORTFOLIO.search(title):
                kind, voice = "Deal coverage", "About member"
            else:
                kind, voice = "Coverage", "About member"

        topics = [k for k, rx in TOPICS.items() if len(rx.findall(blob)) >= (1 if len(blob) < 800 else 3)]
        issues, issue_lines = [], {}
        sents = sentences(text)
        for iss, rxs in ISSUES:
            head = [x for x in (title, r.get("snippet", "")) if any(rx.search(x) for rx in rxs)]
            body = [x for x in sents if any(rx.search(x) for rx in rxs)]
            # a passing mention in a long piece is not a statement on the issue
            if head or len(body) >= 2 or (body and len(text.split()) < 400):
                issues.append(iss["id"])
                issue_lines[iss["id"]] = clip((body or head)[0], 35)
        calls = []
        if voice == "Member":
            for s in sentences(text)[:400]:
                if any(rx.search(s) for rx in CALLS) and len(calls) < 3:
                    calls.append(clip(s, 40))
        people = list(dict.fromkeys(people_in(r, firm) + (person_voice(title, r["firms"], PEOPLE) if r["channel"] in ("press", "podcast") else [])))

        key = ""
        if issues:
            key = issue_lines[issues[0]]
        elif calls:
            key = calls[0]
        elif r.get("subtitle"):
            key = clip(r["subtitle"])
        elif r["channel"] in ("podcast",) and text:
            key = clip(text.split("\n")[0])
        elif r["channel"] == "firm" and text:
            ss = sentences(text)
            key = clip(ss[0]) if ss else ""
        elif r.get("snippet") and r["snippet"].lower() not in title.lower():
            key = clip(r["snippet"])

        rev = reviews.get(r["id"], {})
        pickup = len(story.get(norm(title)[:120], ())) if r["channel"] == "press" else pickups.get(r["id"], {}).get("n", 0)
        stance = rev.get("stance", {})  # {issue_id: "supports NVCA" | "breaks with NVCA" | "mixed" | "neutral"}
        policy_relevant = (bool(issues) and voice == "Member") or r["channel"] == "policy"
        highlights = []
        if any(v == "supports NVCA" for v in stance.values()):
            highlights.append("Supports NVCA position")
        if any(v in ("breaks with NVCA", "mixed") for v in stance.values()):
            highlights.append("Breaks with NVCA position")
        if rev.get("market_call") or (calls and rev.get("market_call") is None and kind in ("Essay or insight", "Op-ed or column")):
            highlights.append("Market call")
        if (r["channel"] == "press" and voice == "Member" and pickup >= 3) or (r["channel"] != "press" and pickup >= 3) or rev.get("most_cited"):
            highlights.append("Most cited")
        if policy_relevant:
            highlights.append("Public policy")

        row = {
            "id": r["id"], "date": r.get("date", ""), "firms": r["firms"], "tier": tier.get(firm, ""), "channel": r["channel"],
            "kind": kind, "voice": voice, "title": title, "url": r.get("url") or r.get("gnews_url", ""), "outlet": r.get("outlet", ""),
            "people": people, "topics": topics, "issues": issues, "stance": stance, "calls": rev.get("calls", calls),
            "key": rev.get("summary") or key, "highlights": highlights, "pickup": pickup, "words": r.get("words", 0),
            "show": r.get("show", ""), "transcript": r.get("transcript", False),
        }
        out.append(row)
        if voice == "Member" and set(issues) - NOSTANCE and r["id"] not in reviews:
            qi = [i for i in issues if i not in NOSTANCE]
            ev = {}
            for iss, rxs in ISSUES:
                if iss["id"] in qi:
                    ev[iss["id"]] = [clip(x, 45) for x in sents if any(rx.search(x) for rx in rxs)][:3] or [issue_lines[iss["id"]]]
            queue.append({"id": r["id"], "firms": r["firms"], "kind": kind, "title": title, "url": row["url"], "issues": qi, "evidence": ev})

    out.sort(key=lambda x: x["date"], reverse=True)
    write_jsonl(os.path.join(DATA, "corpus.jsonl"), out)
    write_jsonl(os.path.join(DATA, "review_queue.jsonl"), queue)
    c = Counter((x["channel"], x["kind"]) for x in out)
    print(len(out), "items;", len(queue), "awaiting stance review")
    for k, v in sorted(c.items()):
        print(f"  {k[0]:8} {k[1]:28} {v}")


if __name__ == "__main__":
    main()
