#!/usr/bin/env python3
"""Vouch sweep: walk the top-N targets' ledgers keeping EVERY entry kind with full
fields (vouches included — sweep.py drops them). Resumable; writes per-target
headers to targets_meta.jsonl for completeness checks in detect_bots.py.

Completeness: the ledger header's vouch_total/slash_total are POINT SUMS, so a
target counts as complete when the fetched entries' point sums reconcile with
the header (truncated responses under-sum). Rate-limit bodies ({'detail': ...})
are treated as retriable errors with a long backoff."""
import json, os, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
HANDLES_F = os.path.join(HERE, "all_handles.jsonl")
OUT = os.path.join(HERE, "all_vouches.jsonl")
META = os.path.join(HERE, "targets_meta.jsonl")
DONE = os.path.join(HERE, "vouch_done.txt")
BASE = "https://api.commonsmade.com/game/events/genesis/targets/{}/ledger"
WORKERS = 8
TOP_N = int(sys.argv[1]) if len(sys.argv) > 1 else 2500  # first N handles by rank

if not os.path.exists(HANDLES_F):
    sys.exit("all_handles.jsonl missing — run fetch_handles.py first")

# rank order, first TOP_N
recs = [json.loads(l) for l in open(HANDLES_F) if l.strip()]
recs = sorted(recs, key=lambda r: r.get("rank") or 10**9)[:TOP_N]

done = set()
if os.path.exists(DONE):
    done = {l.strip() for l in open(DONE) if l.strip()}
todo = [r for r in recs if r["handle"] not in done]
print(f"{len(recs)} targets in scope (top {TOP_N}), {len(done)} done, {len(todo)} to walk", flush=True)

def fetch(rec):
    h = rec["handle"]
    url = BASE.format(urllib.parse.quote(h))
    for attempt in range(6):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.load(r)
            if not isinstance(d, dict) or "entries" not in d:
                # JSON error body (e.g. {'detail': rate_limited}) -> back off hard
                time.sleep(8 * (attempt + 1)); continue
            return rec, d, None
        except urllib.error.HTTPError as ex:
            if ex.code in (429, 503):
                time.sleep(8 * (attempt + 1)); continue
            if attempt == 5:
                return rec, None, f"HTTP {ex.code}"
            time.sleep(1.5 * (attempt + 1))
        except Exception as ex:
            if attempt == 5:
                return rec, None, str(ex)
            time.sleep(1.5 * (attempt + 1))
    return rec, None, "retries exhausted"

n = 0; vouches = 0; errs = 0; incomplete = 0
fout = open(OUT, "a"); fmeta = open(META, "a"); fdone = open(DONE, "a")
with ThreadPoolExecutor(max_workers=WORKERS) as ex:
    futs = {ex.submit(fetch, r): r for r in todo}
    for fut in as_completed(futs):
        rec, d, err = fut.result()
        n += 1
        if err or not isinstance(d, dict):
            errs += 1
            continue
        ents = d.get("entries", [])
        h = rec["handle"]
        vsum = ssum = 0.0
        for e in ents:
            p = e.get("points") or 0.0
            if e.get("kind") == "vouch":
                vouches += 1; vsum += p
            elif e.get("kind") == "slash":
                ssum += p
            fout.write(json.dumps({
                "target": h, "target_rank": rec.get("rank"),
                "kind": e.get("kind"),
                "author_handle": e.get("author_handle"), "author_x_id": e.get("author_x_id"),
                "points": e.get("points"),
                "tweet_created_at": e.get("tweet_created_at"),
                "tweet_id": e.get("tweet_id"), "tweet_url": e.get("tweet_url"),
                "tweet_text": e.get("tweet_text"), "quote": e.get("quote"),
                "author_avatar_url": e.get("author_avatar_url"),
            }) + "\n")
        # header totals are point sums — reconcile to detect truncation
        hv, hs = d.get("vouch_total"), d.get("slash_total")
        ok = ((hv is None or abs(vsum - hv) < 1.0) and
              (hs is None or abs(ssum - hs) < 1.0))
        fmeta.write(json.dumps({
            "handle": h, "rank": rec.get("rank"), "user_id": d.get("user_id"),
            "vouch_sum": hv, "slash_sum": hs, "total_points": d.get("total_points"),
            "reputation_points": d.get("reputation_points"),
            "entries_returned": len(ents), "complete": ok,
            "crawl_ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }) + "\n")
        if ok:
            fdone.write(h + "\n")
        else:
            incomplete += 1
        if n % 100 == 0:
            fout.flush(); fmeta.flush(); fdone.flush()
            print(f"{n}/{len(todo)} walked | {vouches} vouches | {errs} errs | {incomplete} incomplete", flush=True)
fout.flush(); fmeta.flush(); fdone.flush()
print(f"DONE {n}/{len(todo)} | {vouches} vouches | {errs} errs | {incomplete} incomplete", flush=True)
