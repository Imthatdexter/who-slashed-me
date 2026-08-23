#!/usr/bin/env python3
"""Publish gate: bots_full.json (post-review) -> lib/bots.json.

Refuses to run unless bots_full.json carries reviewed:true (set after the
dry-run report in scripts/report/ has been reviewed). Applies the publication
bars, trims exemplar lists, writes the compact published artifact."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "bots_full.json")
OUT = os.path.join(HERE, "..", "lib", "bots.json")
CAP = 8          # max exemplar handles per evidence list
MIN_SIG_PTS = 8  # a "counted" signal for the >=2-signals bar
MIN_SIGS = 2

full = json.load(open(SRC))
if not full.get("meta", {}).get("reviewed") and "--force" not in sys.argv:
    sys.exit("REFUSING: bots_full.json is not reviewed. Inspect scripts/report/bots.html, "
             "then set meta.reviewed = true in bots_full.json (or pass --force to override).")
if "--force" in sys.argv:
    print("note: --force used, publishing unreviewed data (local/dev use)")

m = full["meta"]
bar_t, bar_v = m["pub_bar_targets"], m["pub_bar_vouchers"]

def trim(lst):
    return (lst or [])[:CAP]

targets = []
for t in full["targets"]:
    strong = sum(1 for k, v in t["sig"].items() if v[0] >= MIN_SIG_PTS)
    if t["score"] < bar_t or strong < MIN_SIGS:
        continue
    ev = t["ev"]
    targets.append({
        "h": t["h"], "rank": t["rank"], "score": t["score"], "vouches": t["vouches"],
        "sig": t["sig"],
        "ev": {
            "worst_burst": ev.get("worst_burst"), "floor_frac": ev.get("floor_frac"),
            "recent_frac": ev.get("recent_frac"), "recip_frac": ev.get("recip_frac"),
            "kl": ev.get("kl"),
            "bots_n": ev.get("bots_n", 0), "bots_frac": ev.get("bots_frac", 0),
            "bots": trim(ev.get("bots", [])),
            "rings": [{"n": r["n"], "jaccard": r["jaccard"], "sample": trim(r["sample"])}
                      for r in ev.get("rings", [])],
            "templates": ev.get("templates", [])[:3],
            "tweets": ev.get("tweets", []),
        },
    })

vouchers = []
for v in full["vouchers"]:
    if v["score"] < bar_v or v["vouches"] < 3 or not v.get("hard"):
        continue
    vouchers.append({
        "h": v["h"], "xid": v["xid"], "created": v["created"], "defav": v["defav"],
        "score": v["score"], "vouches": v["vouches"],
        "flagged_targets": v.get("flagged_targets", 0),
        "targets": v["targets"][:CAP], "tweets": v["tweets"], "sig": v["sig"],
    })

out = {
    "meta": {
        "generated_at": m["generated_at"],
        "counts": {"targets": len(targets), "vouchers": len(vouchers), **{
            k: v for k, v in m["counts"].items() if k != "targets"}},
        "weights": m["weights"], "vweights": m["vweights"],
        "baselines": m["baselines"], "min_vouches": m["min_vouches"],
        "pub_bar_targets": bar_t, "pub_bar_vouchers": bar_v,
        "methodology_version": 1,
        "disclaimer": "Anomaly indicators from public ledger data — not proof of automation.",
        "avpfx": "https://pbs.twimg.com/profile_images/",
    },
    "targets": targets, "vouchers": vouchers,
}
json.dump(out, open(OUT, "w"), separators=(",", ":"))
print(f"wrote {OUT}: {len(targets)} targets, {len(vouchers)} vouchers published "
      f"(bars {bar_t}/{bar_v}, >= {MIN_SIGS} signals @ >={MIN_SIG_PTS} pts)")
