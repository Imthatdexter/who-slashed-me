# Slash Registry — Commons Vouch

Live: **https://who-slashed-me.vercel.app**

A leaderboard for the *slash* side of the Commons "Vouch" game (Genesis Season):

- **Most Slashed** — top 100 accounts by slashes taken, with rep-burned and leaderboard rank.
- **Slashers** — who threw slashes: who emptied their clip (maxed at the season cap) and who dealt the most damage.
- **Look up any account** — live, on-demand.

## How the data works (the who-vouched-me method)

There is **no bulk slash feed**. The only source is the Commons ledger endpoint:

```
GET https://api.commonsmade.com/game/events/genesis/targets/{handle}/ledger
```

It returns every vouch/slash an account **received**, plus its leaderboard rank and totals.

- **Live lookup** (`/api/ledger`) fetches **one handle on demand** and caches it 60s. This never trips
  the Commons rate limit — same approach as who-vouched-me — and works for *any* account, always fresh.
- **The ranked boards** can't be built on demand (ranking needs everyone), so they're **precomputed**
  from a crawl into `lib/boards.json`. Bulk-crawling the full ~82k participants **does** hit the Commons
  rate limit (HTTP 429), so the current boards cover the **~4,600 highest-ranked accounts** — which is
  where essentially all slashes land, so the leaders are complete. Any account outside that set still
  resolves via the live lookup.

> Note: a ledger only exposes slashes an account *received*. Slashes *given* can only be reconstructed
> by crawling (they live in other people's ledgers), so the Slashers board is crawl-only — there's no
> live outgoing endpoint.

## Refresh the boards

```bash
cd scripts
python3 fetch_handles.py     # all participant handles           -> all_handles.jsonl
python3 sweep.py             # gentle ledger crawl (resumable)   -> all_slashes.jsonl
cat all_slashes.jsonl >> merged_slashes.jsonl   # fold new slashes into the dataset
python3 fetch_avatars.py     # real pbs.twimg pfps               -> avatars.json
python3 build_boards.py      # aggregate ->                         ../lib/boards.json
cd .. && vercel deploy --prod
```

- `sweep.py` is resumable (tracks `sweep_done.txt`); lower `WORKERS` if you hit HTTP 429.
- `build_boards.py` reads `scripts/merged_slashes.jsonl` (+ `avatars.json`) and writes `lib/boards.json`.
- The ranked boards need a crawl; the **live lookup** (`/api/ledger`) never does, so any account
  always resolves even if it's not in the precomputed set.

## Develop / deploy

```bash
npm install
npm run dev            # http://localhost:3000
vercel deploy --prod   # ship
```

Stack: Next.js 14 (App Router), one API route (`app/api/ledger/route.js`), one client page
(`app/page.js`). Pixelify Sans embedded as a data URI. Unofficial; built on the public Commons API.
