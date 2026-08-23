#!/usr/bin/env python3
"""Paginate the full leaderboard -> all participant handles + rank."""
import json, os, time, urllib.request

HERE = os.path.dirname(__file__)
OUT = os.path.join(HERE, "all_handles.jsonl")
BASE = "https://api.commonsmade.com/game/events/genesis/leaderboard?offset={}&limit=500"

def fetch(off):
    req = urllib.request.Request(BASE.format(off), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)

off = 0; total = None; n = 0
with open(OUT, "w") as f:
    while True:
        for attempt in range(3):
            try:
                d = fetch(off); break
            except Exception as ex:
                if attempt == 2: raise
                time.sleep(2)
        if total is None:
            total = d.get("total_participants") or d.get("total_entries")
            print("total participants:", total, flush=True)
        ents = d.get("entries", [])
        if not ents:
            break
        for e in ents:
            if e.get("x_handle"):
                f.write(json.dumps({"handle": e["x_handle"], "rank": e.get("rank"),
                                    "user_id": e.get("user_id"),
                                    "total_points": e.get("total_points")}) + "\n")
                n += 1
        off += len(ents)
        if off % 5000 == 0:
            print(f"{off} fetched...", flush=True)
        if total and off >= total:
            break
print(f"DONE {n} handles written", flush=True)
