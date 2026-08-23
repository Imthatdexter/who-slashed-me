#!/usr/bin/env python3
"""Paginate the Commons leaderboard -> handle:avatar map (real pbs.twimg pfps).
   Output: scripts/avatars.json  ({handle_lower: stripped_pbs_path_or_full_url})."""
import json, os, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "avatars.json")
UA = {"User-Agent": "Mozilla/5.0"}
BASE = "https://api.commonsmade.com/game/events/genesis/leaderboard?offset={}&limit=500"
PFX = "https://pbs.twimg.com/profile_images/"

av, off, total = {}, 0, None
while True:
    for attempt in range(3):
        try:
            d = json.load(urllib.request.urlopen(urllib.request.Request(BASE.format(off), headers=UA), timeout=40))
            break
        except Exception:
            if attempt == 2: raise
            time.sleep(2)
    ents = d.get("entries", [])
    if total is None: total = d.get("total_participants") or d.get("total_entries")
    if not ents: break
    for e in ents:
        h, u = e.get("x_handle"), e.get("avatar_url")
        if h and u:
            av[h.lower()] = u[len(PFX):] if u.startswith(PFX) else u
    off += len(ents)
    if off % 10000 == 0: print(off, "...", flush=True)
    if total and off >= total: break
json.dump(av, open(OUT, "w"))
print("wrote", OUT, "| avatars:", len(av))
