# Instructions for Grok: X posts from NVCA members

Attach data/members.csv from this repo when you send this. Upload what Grok returns to x_intake/ (handles file once, then one posts file a month, before the 2nd).

---

I run research at the National Venture Capital Association. Attached is our member list (data/members.csv). The `firm` column has the exact firm names I need.

**Step 1, one time: find the accounts.** For every firm in the list, find its official X account and the personal X accounts of its investing partners, managing directors, founders and policy or government-affairs leads. Only include an account if you can tie it to the firm from its bio or from the firm's own site or posts. Skip associates, analysts and operating staff unless they post regularly about venture or policy.

Return a CSV named `handles.csv` with the columns `firm,person,handle,role,evidence`. In `firm`, copy the name exactly as it appears in my list. Leave `person` empty for a firm's own account. In `evidence`, put a URL or a few words showing the tie to the firm. Don't guess: leave a firm out rather than include an account you aren't sure of.

**Step 2, every month: collect posts.** Using the handles in handles.csv, collect every post from the previous calendar month that states a view. For the first run, cover January 1, 2025 through today.

Include:
- Original posts and threads (join a thread's posts into one row, in order).
- Quote posts, with the quoted text in brackets after the author's own words.
- Replies of 30 words or more that make an argument.

Topics include:
- Public policy: tax, QSBS, carried interest, SEC rules, AI regulation, immigration, CFIUS and China investment, energy permitting, drug pricing and FDA, antitrust, tariffs, crypto rules, federal research funding.
- The venture market: fundraising, LPs, valuations, exits, IPOs, an AI bubble.
- Predictions.
- Investment theses.
- Advice to founders.

Leave out:
- Reposts with no added text.
- Congratulations on deals, hires or fund closes.
- Event promotion.
- Job posts.
- Personal or family posts.
- Sports.
- Posts under 15 words.

Return a CSV named `YYYY-MM.csv` (the month covered) with exactly these columns: `firm,person,handle,date,url,text`.
- `firm`: exactly as in my list.
- `person`: the person's name, or empty for a firm account.
- `handle`: without the @.
- `date`: YYYY-MM-DD.
- `url`: the post's own x.com URL.
- `text`: the full text of the post, unedited.

One row per post or thread. Quote all fields, and use UTF-8.

Don't summarize, paraphrase or invent anything. Every row must be a real post you can link to. If you couldn't reach an account or a month, list those after the CSV.
