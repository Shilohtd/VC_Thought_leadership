# Innovation Policy Research tracker: monthly runbook

Purpose: collect academic papers, government reports and think-tank work on venture capital, entrepreneurship, R&D, technology transfer and innovation policy; tag them by topic and NVCA policy issue; flag work that supports or challenges NVCA positions, studies venture capital directly, introduces new data, or is among the most cited; keep a searchable page. Owner: Shiloh Tillemann-Dick, NVCA Research Director. Corpus starts 2025-01-01. Lives in research/ of Shilohtd/VC_Thought_leadership; it shares collect/common.py, collect/discover.py, collect/firm_content.py and config/nvca_positions.json with Member Voices at the repo root.

Outputs every month: the search page artifact (slug in research/site/ARTIFACT.txt) republished; commits pushed to main; a short message to Shiloh.

Window: from the newest `built` date in research/site/meta.json to today, re-collecting 7 days back.

## Rules
- Real data or no data. Every item links to the source that was loaded. Never take a title, author, finding or stance from memory or from a search snippet alone.
- Use the User-Agent in collect/common.py. No personal email in any request. Do not disable TLS checks or get around a site that blocks automated access (blocked sites are covered by Google News site search instead).
- Texts stay in research/data/texts/ in this private repo; the page carries titles, a key line of 35 words at most and keywords, never full text.

## Scope
research/collect/lexicon.py defines it: a piece is in if its title names an innovation theme, or its text returns to one at least three times, or it is substantially about two of the topics. Change the vocabulary there, not in the collectors.

## Sources
- research/config/journals.csv: journals pulled whole from OpenAlex (mode all) or searched for innovation terms (mode search, for general-science journals). Add a journal by name; openalex.py resolves its id.
- NBER working papers (nber.py).
- Congressional Research Service reports (crs.py, needs DATA_GOV_KEY).
- research/config/institutions.csv: think tanks, foundations, university centers and agencies (GAO, CBO, the Fed Board and regional banks, NCSES, SBA Advocacy and others). institutions.py reads their feeds and sitemaps with full text; news_site.py adds a dated Google News site: search for each, which also covers sites that block scripts (AEI, Cato, Mercatus and others).

## Steps
1. Setup. Attach and clone Shilohtd/VC_Thought_leadership (push). `pip install --break-system-packages trafilatura feedparser rapidfuzz pypdf`. Set DATA_GOV_KEY.
2. Collect (START = window start minus 7 days, END = today), in parallel:
   - `python3 research/collect/openalex.py START END`
   - `python3 research/collect/nber.py START END`
   - `python3 research/collect/crs.py START END`
   - `python3 research/collect/institutions.py START END`
   - `python3 research/collect/news_site.py START END`
3. `python3 research/classify.py`.
4. Review. For each item in research/data/review_queue.jsonl (work touching an NVCA policy issue), read it (research/data/texts/<id>.txt, or the URL) and append to research/data/reviews.jsonl:
   `{"id": ..., "stance": {"<issue id>": "supports NVCA" | "breaks with NVCA" | "mixed" | "neutral" | "not assessed"}, "summary": "<the main finding in one plain sentence, 35 words at most, your words>", "reviewed": "<date>"}`
   - Stance asks whether the work's evidence or argument supports or cuts against NVCA's position on that issue (config/nvca_positions.json). A study finding QSBS benefits flow mostly to the wealthy with little effect on startup formation challenges NVCA's position; one finding the R&D expensing change cut startup R&D supports it. Neutral when it describes without a finding either way. "not assessed" only when the text cannot be loaded.
   - Write a summary for every VC-focused or most-cited academic item too, even without an issue.
   Then `python3 research/classify.py` again.
5. `python3 research/build_site.py`, check research/site/index.html in headless Chrome (no script errors, results render), republish the artifact with research/site/index.html, items.gz.b64.txt and meta.json, mode patch.
6. Commit (`Research tracker run <today>`) and push to main. Never commit research/data/raw/pages/ or research/data/raw/gnews/.
7. Message Shiloh: count of new items; then new work challenging NVCA positions, new work supporting them, notable venture capital studies, and new government reports (GAO, CBO, CRS, Fed), each with source and one line; then the page link. No em dashes.

## Known gaps
- SSRN blocks scripts; papers there appear only once they reach NBER, a listed journal or OpenAlex.
- Google News site search returns titles and dates only; those items have no text until a feed or page fetch supplies it, so they are tagged from the title.
- GAO's site blocks scripts; GAO reports come in through Google News site search and its RSS feed.
