#!/usr/bin/env python3
"""Walk /targets/{handle}/ledger for a list of handles; record every slash (historical)."""
import json, os, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(__file__)
HANDLES = [h.strip() for h in open(os.path.join(HERE, "top1000.txt")) if h.strip()]
OUT = os.path.join(HERE, "ledger_slashes.jsonl")
BASE = "https://api.commonsmade.com/game/events/genesis/targets/{}/ledger"

def fetch(handle):
    url = BASE.format(urllib.parse.quote(handle))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return handle, json.load(r)
        except Exception as ex:
            if attempt == 2:
                return handle, {"_err": str(ex)}
            time.sleep(1.5 * (attempt + 1))

done = 0; errs = 0; slashes = 0
with open(OUT, "w") as out, ThreadPoolExecutor(max_workers=6) as ex:
    futs = {ex.submit(fetch, h): h for h in HANDLES}
    for fut in as_completed(futs):
        handle, d = fut.result()
        done += 1
        if not isinstance(d, dict) or "_err" in d:
            errs += 1
        else:
            for e in d.get("entries", []):
                if e.get("kind") != "slash":
                    continue
                slashes += 1
                out.write(json.dumps({
                    "target_handle": handle,
                    "target_rank": d.get("rank"),
                    "author_handle": e.get("author_handle"),
                    "author_x_id": e.get("author_x_id"),
                    "points": e.get("points"),
                    "tweet_created_at": e.get("tweet_created_at"),
                    "tweet_url": e.get("tweet_url"),
                }) + "\n")
        if done % 50 == 0:
            print(f"{done}/{len(HANDLES)} walked, {slashes} slashes, {errs} errs", flush=True)
print(f"DONE {done}/{len(HANDLES)}, {slashes} slashes recorded, {errs} errs", flush=True)
