#!/usr/bin/env python3
"""Aggregate scripts/merged_slashes.jsonl (+ scripts/avatars.json) -> lib/boards.json.
   Row shapes:  received = [handle, slashes, dmg, rank, lb_rank, avatar]
                given    = [handle, slashes, dmg, rank, avatar]
   `avatar` is the pbs path with the common prefix stripped (see meta.avpfx)."""
import json, os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "merged_slashes.jsonl")
AVF = os.path.join(HERE, "avatars.json")
OUT = os.path.join(HERE, "..", "lib", "boards.json")
CAP = 7  # season slash cap at snapshot

av = json.load(open(AVF)) if os.path.exists(AVF) else {}
recv = defaultdict(lambda: {"n": 0, "dmg": 0.0, "lb": None})
given = defaultdict(lambda: {"n": 0, "dmg": 0.0})
seen = set()
for line in open(SRC):
    e = json.loads(line)
    k = (e.get("author_x_id"), e.get("target_handle"), e.get("tweet_created_at"))
    if k in seen:
        continue
    seen.add(k)
    r, g, p = e["target_handle"], e.get("author_handle"), abs(e.get("points") or 0.0)
    recv[r]["n"] += 1; recv[r]["dmg"] += p
    if e.get("target_rank") is not None: recv[r]["lb"] = e["target_rank"]
    if g:
        given[g]["n"] += 1; given[g]["dmg"] += p

A = lambda h: av.get(h.lower())
def ranked(d, lb=False):
    rows = sorted(d.items(), key=lambda kv: (kv[1]["n"], kv[1]["dmg"]), reverse=True)
    out, pn, rk = [], None, 0
    for i, (h, v) in enumerate(rows):
        if v["n"] != pn: rk = i + 1; pn = v["n"]
        out.append([h, v["n"], round(v["dmg"]), rk] + ([v["lb"]] if lb else []) + [A(h)])
    return out

rr, gr = ranked(recv, True), ranked(given)
meta = {
    "cap": CAP, "snapshot": "2026-08-24T17:00:00Z",
    "coverage": "~4,600 highest-ranked accounts (precomputed). Any account can be looked up live.",
    "avpfx": "https://pbs.twimg.com/profile_images/",
    "totalSlashes": sum(v["n"] for v in recv.values()),
    "totalDmg": round(sum(v["dmg"] for v in recv.values())),
    "accountsSlashed": len(recv), "slashers": len(given),
    "maxed": sum(1 for v in given.values() if v["n"] >= CAP),
    "maxRecvN": rr[0][1] if rr else 1, "maxGivenN": gr[0][1] if gr else 1,
}
json.dump({"meta": meta, "received": rr, "given": gr}, open(OUT, "w"), separators=(",", ":"))
print(f"wrote {OUT} | received {len(rr)} given {len(gr)} slashes {meta['totalSlashes']}")
