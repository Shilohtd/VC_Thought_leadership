# NVCA Member Voices: monthly runbook

Purpose: collect, categorize and highlight public statements and thought leadership from NVCA member firms and their people, and keep a searchable page of it. Owner: Shiloh Tillemann-Dick, NVCA Research Director. Corpus starts 2025-01-01.

Outputs every month:
- The search page artifact "NVCA Member Voices" (built from site/), republished with the new data. Its slug is in site/ARTIFACT.txt.
- A short message to Shiloh: the month's most notable items under each highlight.
- Everything committed to this repo (Shilohtd/VC_Thought_leadership) and pushed to main.

Window: from the previous run's end date (newest `built` in site/meta.json) to today. Re-collect 7 days back to catch late indexing.

## Rules
- Real data or no data. Every item links to a source that was loaded. Never take a name, date, quote or stance from memory or from a search snippet alone.
- Use the User-Agent in collect/common.py; SEC requests use the one in collect/policy.py. No personal email in any User-Agent. Do not disable TLS checks or get around a site that blocks automated access.
- A press or comment-letter name match counts only once it is the member, not a namesake (config/exclude.csv, config/press_queries.csv).
- Full article text stays in data/texts/ in this private repo. The search page carries titles, a short key line (30-40 words at most) and keywords, never full text.

## Layout
- data/members.csv: NVCA members (firm, domain, top25, site). Refresh from member_monitor/snapshots/nvca_members_latest.csv and member_domains.csv in Shilohtd/NVCA_NON_MEMBER_MONITOR.
- data/people.csv: member people from the member monitor's latest team-page snapshots (collect/people.py).
- data/people_links.csv: X, Substack, Medium, beehiiv and blog links found on member team and bio pages (evidence = the page); data/people_harvested.csv: names from those pages; data/substack_people.csv: Substack profiles found by name, verified only when tied to the firm; data/person_sources.json: the personal channels collected each month.
- x_intake/handles_reconciled.csv: Grok's handles checked against the firm sites (confirmed, site_only, conflict, grok_only).
- data/sources.json: each member's channels (feeds, sitemaps, Substack, Medium, beehiiv, YouTube, podcast links), from collect/discover.py.
- data/raw/*.jsonl: raw items per channel. data/raw/pages/: page cache. data/texts/<id>.txt: extracted text.
- data/corpus.jsonl: merged, categorized items (classify.py). data/reviews.jsonl: stance and market-call judgments (step 5). data/review_queue.jsonl: items still needing one.
- config/nvca_positions.json: NVCA's positions by issue (from nvca.org issue pages) with matching patterns, plus market-call patterns. config/aliases.csv, exclude.csv, corporate.csv (corporate parents: keep only venture-arm items), press_queries.csv (search phrases for ambiguous names), policy_names.csv (exact organization names required before a comment or testimony counts for an ambiguous name): name handling. Every new namesake you find goes into one of these.
- config/skip_firms.csv: members left out entirely (no working site or LinkedIn page to anchor them and a name shared with unrelated organizations). common.members() and classify.py both honor it. Add a firm here when everything filed under it turns out to be a namesake and it has no site and LinkedIn page of its own; if it has both, write a strict query in press_queries.csv instead.
- x_intake/: CSVs of posts on X gathered outside the pipeline (collect/x_import.py documents the columns).
- config/linkedin_pages.csv: each top-25% member's LinkedIn company page (firm, linkedin_url, note), taken from the firm's own site and checked on LinkedIn. data/raw/linkedin_items.jsonl: their posts and reposts (collect/linkedin.py).
- site/: index.html (the page), items.json and meta.json (built by build_site.py).

## Steps
1. Setup. Attach and clone Shilohtd/VC_Thought_leadership (push) and Shilohtd/NVCA_NON_MEMBER_MONITOR (read). `pip install --break-system-packages trafilatura feedparser rapidfuzz pypdf playwright` (Chrome at /usr/bin/google-chrome, or `playwright install chromium`).
2. Members and people. (People's own channels: every January, and for any new member, run `python3 collect/people_links.py <path to NVCA_NON_MEMBER_MONITOR>` to pull X, Substack, Medium, beehiiv and blog links from team and bio pages, then `python3 collect/substack_people.py` to search Substack by name, keeping only profiles tied to the firm; it resumes from its cache, so run it every month until "still to search" is 0. Then `python3 collect/reconcile_handles.py` to check Grok's X handles against the firm sites.)
    Copy the latest member list into data/members.csv (keep columns firm,domain,team_url,note,top25,site). For any new member, run `python3 collect/discover.py --only "<firm>" --render`. Then `python3 collect/people.py <path to NVCA_NON_MEMBER_MONITOR>`. Every January, rerun discover.py for all members.
3. Collect (START = window start minus 7 days, END = today):
   - `python3 collect/firm_content.py START END --max-per-firm 150`
   - `python3 collect/person_channels.py START END` (partners' personal newsletters and blogs)
   - `python3 collect/press.py START END`
   - `python3 collect/podcasts.py START END`
   - `python3 collect/policy.py START END --sec-only` (SEC comment files)
   - with DATA_GOV_KEY set: `python3 collect/policy.py START END --federal-only regs` and `... --federal-only hearings` (regulations.gov comments; congressional witnesses for the current Congress, 119th through 2026: change the Congress number in hearings() in January 2027)
   - `python3 collect/x_import.py` (if x_intake/ has new files)
   - with BRIGHTDATA_API_KEY set: `python3 collect/linkedin.py --per-page 30` (firm company pages in config/linkedin_pages.csv, through Bright Data's posts scraper; takes about 25 minutes; billed per post returned, free up to 5,000 a month. The per_page column sets each page's cap; after the run, raise the cap of any page whose posts for the month reached it, and keep the column's total plus the people pulls under 5,000)
   - with BRIGHTDATA_API_KEY set: `python3 collect/linkedin.py --people` (the watch list in config/linkedin_people.csv; about 480 records a run. A profile returns only its 10 most recent own posts, so this one is worth running weekly: four runs a month plus the firm pages is about 4,800 of the 5,000 free records)
   Press takes about 20 minutes per month of window; run collectors in parallel.
4. `python3 classify.py`, then `python3 collect/pickup.py`, then `python3 classify.py` again.
5. Review. Open data/review_queue.jsonl. For each item (members' own words touching an NVCA issue), read the source (data/texts/<id>.txt, or the URL) and append one line to data/reviews.jsonl:
   `{"id": ..., "stance": {"<issue id>": "supports NVCA" | "breaks with NVCA" | "mixed" | "neutral"}, "market_call": true|false|null, "calls": [...], "summary": "<one plain sentence, 30 words at most, in your words>", "reviewed": "<date>"}`
   - Stance compares what the piece argues with NVCA's position in config/nvca_positions.json for that issue. "neutral" when it mentions the issue without taking a side. Mention is not support.
   - Also confirm each SEC comment letter or memo is from the member (needs_confirm in raw/policy_items.jsonl); if not, add the name to config/exclude.csv.
   - Market calls: for each essay, op-ed or interview with candidate call sentences, keep only real, checkable predictions (a direction or number and a time frame); set market_call false otherwise.
   Then `python3 classify.py` again.
6. `python3 build_site.py`, check site/index.html in headless Chrome (no console errors, results render, filters work), then republish the artifact (slug in site/ARTIFACT.txt) with index.html, items.json and meta.json, mode patch.
7. Commit (`Member voices run <today>`) and push to main. Never commit data/raw/pages/.
8. Message Shiloh: count of new items; then, briefly, new breaks with NVCA positions, new support, notable market calls, the most-cited pieces, and policy statements (comment letters, testimony); then the page link. No em dashes.

## Known gaps
- X needs a login: X comes in only through x_intake/ (Grok instructions to follow).
- LinkedIn: firm company pages for the top-25% members plus the members with no X presence (160 pages in config/linkedin_pages.csv, 67 of them added 2026-12-02; 18 of those show no public activity and 21 more firms have no page found). Each page's per_page is fitted to what it posts, so the month's firm pull is about 2,300 records. People marked cadence = monthly in config/linkedin_people.csv are pulled only by the run on the 2nd; the rest are pulled again on the 9th, 16th and 23rd. Whole month: about 3,500 of the 5,000 free records. The busiest pages (a16z, TechStars, Lightspeed, Menlo, Bessemer, 500 Global) post more than 30 a month, so a monthly run misses some of theirs. People: 41 profiles in config/linkedin_people.csv (26 at member firms, 15 others on a watch list kept out of the member corpus in data/raw/linkedin_watch_items.jsonl); 10 own posts per pull at most, so anyone posting more than that between runs is sampled, not covered (Seb Johnson, Elizabeth Yin, Jason Calacanis, Adeo Ressi, Jason Lemkin post 50 or more a month). Eight names on the list have no profile address yet. No page found for Citi Ventures, NewView Capital or Novartis Venture Fund; Amazon, Fidelity, Lockheed Martin and NVIDIA have only the parent's page and are left out; ARCH, JJDC, Threshold and Versant pages show no public activity; CapitalG returned nothing.
- YouTube video pages require sign-in from cloud servers: only each firm channel's latest ~15 videos are dated, from its RSS feed. Most firm video is also on their podcast feeds.
- Podcast transcripts only where the feed publishes one; otherwise the episode description.
- Press: Google News returns headlines and outlets, not article text, so press quotes are found from headlines naming a member's person as the speaker. Coverage that quotes a partner only in the body is filed as coverage of the firm.
- Sites built entirely in script with no feed or sitemap (Lightspeed, some others) yield little firm content; their voices come in through press and podcasts.
