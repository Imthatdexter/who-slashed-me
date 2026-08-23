#!/usr/bin/env python3
"""Full sweep: walk every participant's target-ledger, record all slashes. Resumable."""
import json, os, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(__file__)
HANDLES = [json.loads(l) for l in open(os.path.join(HERE, "all_handles.jsonl"))]
OUT = os.path.join(HERE, "all_slashes.jsonl")
DONE = os.path.join(HERE, "sweep_done.txt")
BASE = "https://api.commonsmade.com/game/events/genesis/targets/{}/ledger"
WORKERS = 16

done = set()
if os.path.exists(DONE):
    done = {l.strip() for l in open(DONE) if l.strip()}
todo = [h for h in HANDLES if h["handle"] not in done]
print(f"{len(HANDLES)} total, {len(done)} already done, {len(todo)} to walk", flush=True)

def fetch(rec):
    h = rec["handle"]
    url = BASE.format(urllib.parse.quote(h))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return rec, json.load(r), None
        except Exception as ex:
            if attempt == 2:
                return rec, None, str(ex)
            time.sleep(1.0 * (attempt + 1))

n = 0; slashes = 0; errs = 0
fout = open(OUT, "a"); fdone = open(DONE, "a")
with ThreadPoolExecutor(max_workers=WORKERS) as ex:
    futs = {ex.submit(fetch, r): r for r in todo}
    for fut in as_completed(futs):
        rec, d, err = fut.result()
        n += 1
        if err or not isinstance(d, dict):
            errs += 1
        else:
            for e in d.get("entries", []):
                if e.get("kind") != "slash":
                    continue
                slashes += 1
                fout.write(json.dumps({
                    "target_handle": rec["handle"], "target_rank": rec.get("rank"),
                    "author_handle": e.get("author_handle"), "author_x_id": e.get("author_x_id"),
                    "points": e.get("points"), "tweet_created_at": e.get("tweet_created_at"),
                    "tweet_url": e.get("tweet_url"),
                }) + "\n")
            fdone.write(rec["handle"] + "\n")
        if n % 1000 == 0:
            fout.flush(); fdone.flush()
            print(f"{n}/{len(todo)} walked | {slashes} slashes | {errs} errs", flush=True)
fout.flush(); fdone.flush()
print(f"DONE {n}/{len(todo)} | {slashes} slashes this run | {errs} errs", flush=True)
