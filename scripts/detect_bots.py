#!/usr/bin/env python3
"""Bot Watch detection: score targets (farmed-account anomaly) and vouchers
(farm-member anomaly) from the vouch sweep. Emits bots_full.json plus a dry-run
HTML/CSV report for review. Nothing here publishes — build_bots.py is the gate.

Usage:
  python3 detect_bots.py                # full run -> bots_full.json + report/
  python3 detect_bots.py --null-test    # additionally recompute S1 on shuffled time
"""
import json, os, math, random, sys, argparse
from collections import defaultdict, Counter
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
VOUCHES_F = os.path.join(HERE, "all_vouches.jsonl")
META_F = os.path.join(HERE, "targets_meta.jsonl")
HANDLES_F = os.path.join(HERE, "all_handles.jsonl")
OUT_F = os.path.join(HERE, "bots_full.json")
REPORT_DIR = os.path.join(HERE, "report")

SNOWFLAKE_EPOCH = 1288834974657
MIN_VOUCHES = 25          # sample-size floor for stable per-target fractions
BURST_WIN_S = 600         # 10-minute burst window
BURST_MIN_N = 6           # absolute minimum authors in a window to qualify
CLUSTER_DAYS = 7          # creation-date clustering window
RING_MIN_SIZE = 5
RING_MIN_JACCARD = 0.6
TEMPLATE_MIN_AUTHORS = 3
PUB_BAR_TARGET, PUB_BAR_VOUCHER = 55, 60

W = {  # target signal weights (sum 100)
    "burst": 20, "recency": 18, "clustering": 12,
    "rings": 15, "tiers": 15, "templates": 10, "cosmetic": 10,
}
VW = {  # voucher signal weights (sum 100)
    "age": 25, "ring": 20, "template": 15, "avatar": 15, "session": 15, "handle": 10,
}

def snowflake_ms(xid):
    try:
        return (int(xid) >> 22) + SNOWFLAKE_EPOCH
    except (TypeError, ValueError):
        return None

def parse_ts(s):
    if not s: return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None

def pct(values, p):
    """linear-interpolated percentile of a list"""
    if not values: return 0.0
    s = sorted(values); k = (len(s) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    if lo == hi: return float(s[lo])
    return s[lo] * (hi - k) + s[hi] * (k - lo)

def norm(v, p50, p95):
    """map v onto 0..1 given population p50 (->0) and p95 (->1)"""
    if p95 <= p50: return 1.0 if v > p50 else 0.0
    return max(0.0, min(1.0, (v - p50) / (p95 - p50)))

def clamp01(v): return max(0.0, min(1.0, v))

def norm_template(text):
    """lowercase, mask mentions/urls/digits, strip punctuation -> template"""
    import re
    t = (text or "").lower()
    t = re.sub(r"https?://\S+", " u ", t)
    t = re.sub(r"@\w+", " @t ", t)
    t = re.sub(r"\d+", " # ", t)
    t = re.sub(r"[^\w @#]", " ", t)
    return " ".join(t.split())

CANON_WORDS = {"vouch", "vouching", "vouched", "im", "i", "hey", "hello", "gm", "commonsmade", "please", "pls"}
def is_canonical(tpl):
    """plain-form vouch tweets are the game's intended usage -> no template signal"""
    words = [w for w in tpl.split() if w not in ("@t", "#", "u")]
    return all(w in CANON_WORDS for w in words)

def digit_handle(h):
    if not h: return False
    tail = h.rstrip("0123456789")
    digits = len(h) - len(tail)
    return digits >= 3 or (sum(c.isdigit() for c in h) / max(1, len(h)) >= 0.3 and "_" not in h)

def default_avatar(url):
    return (not url) or ("default_profile" in url)

def kl_divergence(obs, exp_total):
    """KL(obs || global) over integer-bucketed counts; smoothed."""
    tot = sum(obs.values())
    if tot == 0: return 0.0
    kl = 0.0
    keys = set(obs) | set(exp_total)
    gtot = sum(exp_total.values()) or 1
    for k in keys:
        p = (obs.get(k, 0) + 0.5) / (tot + 0.5 * len(keys))
        q = (exp_total.get(k, 0) + 0.5) / (gtot + 0.5 * len(keys))
        kl += p * math.log2(p / q)
    return kl

# ---------------------------------------------------------------- load
def load():
    seen = set()
    vouches = []          # list of dicts (kind == vouch), deduped
    slashes_at = defaultdict(set)  # target -> set(author) (for context only)
    tmeta = {}
    if os.path.exists(META_F):
        for l in open(META_F):
            m = json.loads(l); tmeta[m["handle"]] = m
    for l in open(VOUCHES_F):
        e = json.loads(l)
        k = (e.get("author_x_id"), e.get("tweet_id"))
        if k in seen or not k[0] or not k[1]: continue
        seen.add(k)
        if e.get("kind") == "vouch":
            vouches.append(e)
        elif e.get("kind") == "slash":
            slashes_at[e["target"]].add(e.get("author_handle"))
    return vouches, tmeta, slashes_at

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--null-test", action="store_true")
    ap.add_argument("--game-start", default=None, help="override game start ISO ts")
    a = ap.parse_args()

    vouches, tmeta, slashes_at = load()
    print(f"loaded {len(vouches)} vouches, {len(tmeta)} target headers", flush=True)

    # ---- derive per-entry fields -------------------------------------
    floor = min((e["points"] for e in vouches if e.get("points") is not None), default=350.0)
    floor = math.floor(floor)  # tier base (expected 350)
    # "game era" = created on/after this date -> clearly created for the game.
    # Season window observed in data: 2026-08-13..23; use a ~6-week pre-season margin
    # to catch late-registered farm accounts, not the season start itself.
    game_start = parse_ts(a.game_start) if a.game_start else parse_ts("2026-07-01T00:00:00Z")
    season_min = min((parse_ts(e.get("tweet_created_at")) for e in vouches
                      if e.get("tweet_created_at")), default=None)
    season_max = max((parse_ts(e.get("tweet_created_at")) for e in vouches
                      if e.get("tweet_created_at")), default=None)
    print(f"tier base (floor): {floor} | game era: "
          f"{datetime.fromtimestamp(game_start, tz=timezone.utc).date().isoformat()} | "
          f"season window: {datetime.fromtimestamp(season_min, tz=timezone.utc).date() if season_min else '?'}"
          f" -> {datetime.fromtimestamp(season_max, tz=timezone.utc).date() if season_max else '?'}", flush=True)

    for e in vouches:
        e["_ts"] = parse_ts(e.get("tweet_created_at")) or 0
        e["_created"] = snowflake_ms(e.get("author_x_id"))
        e["_lowqual"] = e["_created"] is not None and (e["_created"] / 1000.0) >= game_start
        e["_floor"] = (e.get("points") or 0) <= floor + 1
        e["_tpl"] = norm_template(e.get("tweet_text"))
        e["_canon"] = is_canonical(e["_tpl"])
        e["_defav"] = default_avatar(e.get("author_avatar_url"))
        e["_dighdl"] = digit_handle(e.get("author_handle"))

    by_target = defaultdict(list)
    by_author = defaultdict(list)
    author_meta = {}
    for e in vouches:
        by_target[e["target"]].append(e)
        by_author[e.get("author_handle")].append(e)
        am = author_meta.setdefault(e.get("author_handle"), {})
        if e.get("author_x_id"): am["xid"] = e["author_x_id"]
        if e["_created"]: am["created"] = e["_created"]
        if e.get("author_avatar_url"): am["defav"] = e["_defav"]
    print(f"{len(by_target)} targets | {len(by_author)} distinct voucher authors", flush=True)

    # ---- global baselines ---------------------------------------------
    global_tiers = Counter()
    for e in vouches:
        global_tiers[min(30, max(1, round((e.get("points") or 0) / floor)))] += 1
    all_created = sorted({e["_created"] for e in vouches if e["_created"]})
    # densest global CLUSTER_DAYS window -> expected share for lift denominator
    week_counts = Counter(int(c // 86400 // CLUSTER_DAYS) for c in all_created)
    dense_week_frac = (max(week_counts.values()) / len(all_created)) if all_created else 0.0
    handles = [json.loads(l) for l in open(HANDLES_F)] if os.path.exists(HANDLES_F) else []
    base_dig = sum(1 for h in handles if digit_handle(h.get("handle"))) / max(1, len(handles))
    base_defav = sum(1 for e in vouches if e["_defav"]) / max(1, len(vouches))
    print(f"global densest-week fraction: {dense_week_frac:.3f} | digit-handle base rate: {base_dig:.3f} "
          f"| default-avatar rate: {base_defav:.3f}", flush=True)

    # ---- S4 rings first (needed by target scoring) ---------------------
    # connect authors that share >= 2 targets via target-pair signatures (<= C(9,2) per author)
    pair_authors = defaultdict(set)
    for ah, ents in by_author.items():
        ts = sorted({e["target"] for e in ents})
        if len(ts) < 2: continue
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                pair_authors[(ts[i], ts[j])].add(ah)
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry: parent[rx] = ry
    for (t1, t2), ahs in pair_authors.items():
        if len(ahs) >= TEMPLATE_MIN_AUTHORS:
            it = iter(ahs); first = next(it)
            for other in it: union(first, other)
    comps = defaultdict(set)
    for ah in parent: comps[find(ah)].add(ah)
    rings = {}           # author -> ring dict
    ring_list = []
    for members in comps.values():
        if len(members) < RING_MIN_SIZE: continue
        # mean pairwise Jaccard on a sample (components can be large)
        ml = sorted(members)
        tsets = {m: {e["target"] for e in by_author[m]} for m in ml}
        random.seed(42)
        pairs = [(random.choice(ml), random.choice(ml)) for _ in range(min(200, len(ml) * 3))]
        js = [len(tsets[x] & tsets[y]) / max(1, len(tsets[x] | tsets[y])) for x, y in pairs if x != y]
        mj = sum(js) / max(1, len(js))
        if mj < RING_MIN_JACCARD: continue
        rec = sum(1 for m in ml if (author_meta[m].get("created") or 0) / 1000.0 >= game_start) / len(ml)
        rd = {"n": len(ml), "jaccard": round(mj, 2), "recent_frac": rec, "members": set(ml)}
        ring_list.append(rd)
        for m in ml: rings[m] = rd
    ring_list.sort(key=lambda r: -r["n"])
    print(f"rings: {len(ring_list)} components >= {RING_MIN_SIZE} members (jaccard >= {RING_MIN_JACCARD})", flush=True)

    # ---- shared distinctive templates (global, >= TEMPLATE_MIN_AUTHORS authors)
    tpl_authors = defaultdict(set)
    for e in vouches:
        if not e["_canon"]:
            tpl_authors[(e["_tpl"], e["target"])].add(e.get("author_handle"))
    shared_tpl = {k for k, v in tpl_authors.items() if len(v) >= TEMPLATE_MIN_AUTHORS}

    # ---- target signals ------------------------------------------------
    def burst_metric(ents, shuffle=False):
        """max over 10-min windows of n * lowqual_frac (S1 core).
        shuffle=True draws the null: same vouch count and same low-quality count,
        but timestamps uniform over the target's own activity span — bursts must
        beat this to count as coordination."""
        ts = sorted((e["_ts"], e["_lowqual"] or e["_floor"]) for e in ents)
        if shuffle:
            random.seed(1234)
            if len(ts) > 1:
                lo, hi = ts[0][0], ts[-1][0]
                span = max(hi - lo, 1.0)
                flags = [lq for _, lq in ts]
                random.shuffle(flags)
                ts = sorted((lo + random.random() * span, f) for f in flags)
        best_n, best_lqf, best = 0, 0.0, 0.0
        for i in range(len(ts)):
            t0, _ = ts[i]; j = i; n = 0; lq = 0
            while j < len(ts) and ts[j][0] - t0 <= BURST_WIN_S:
                n += 1; lq += ts[j][1]; j += 1
            if n >= BURST_MIN_N:
                lqf = lq / n
                val = n * lqf
                if val > best: best, best_n, best_lqf = val, n, lqf
        return best, best_n, best_lqf

    pre = []  # population values for percentile baselines
    tgt_raw = {}
    for t, ents in by_target.items():
        if len(ents) < MIN_VOUCHES: continue
        b, bn, blqf = burst_metric(ents)
        n = len(ents)
        recent = sum(1 for e in ents if e["_lowqual"]) / n
        fl = sum(1 for e in ents if e["_floor"]) / n
        tiers = Counter(min(30, max(1, round((e.get("points") or 0) / floor))) for e in ents)
        kl = kl_divergence(tiers, global_tiers)
        # creation clustering: densest CLUSTER_DAYS window of unique author creations
        ucreated = sorted({e["_created"] for e in ents if e["_created"]})
        wk = Counter(int(c // 86400 // CLUSTER_DAYS) for c in ucreated)
        cmax = max(wk.values()) if wk else 0
        lift = cmax / max(1.0, len(ucreated) * dense_week_frac)
        ring_frac = sum(1 for e in ents if e.get("author_handle") in rings) / n
        tpls = sum(1 for e in ents if not e["_canon"] and (e["_tpl"], t) in shared_tpl) / n
        defav = sum(1 for e in ents if e["_defav"]) / n
        digh = sum(1 for e in ents if e["_dighdl"]) / n
        tgt_raw[t] = dict(n=n, burst=b, burst_n=bn, burst_lqf=blqf, recent=recent, floor=fl,
                          kl=kl, cmax=cmax, lift=lift, ring_frac=ring_frac, tpl=tpls,
                          defav=defav, digh=digh)
        pre.append(tgt_raw[t])

    def pctl(key): return (pct([r[key] for r in pre], 50), pct([r[key] for r in pre], 95))
    BURST50, BURST95 = pctl("burst"); FL50, FL95 = pctl("floor")
    KL50, KL95 = pctl("kl"); LIFT_LOG50, LIFT_LOG95 = pctl("lift_log") if False else (0.0, math.log10(20))
    TPL50, TPL95 = pctl("tpl"); RING50, RING95 = pctl("ring_frac")
    DEF50, DEF95 = pctl("defav"); DIG50, DIG95 = pctl("digh")
    baselines = {"burst_p50": round(BURST50, 2), "burst_p95": round(BURST95, 2),
                 "floor_p50": round(FL50, 3), "floor_p95": round(FL95, 3),
                 "kl_p50": round(KL50, 3), "kl_p95": round(KL95, 3),
                 "ring_p50": round(RING50, 3), "ring_p95": round(RING95, 3),
                 "tpl_p50": round(TPL50, 3), "tpl_p95": round(TPL95, 3),
                 "defav_base": round(base_defav, 3), "dighdl_base": round(base_dig, 3),
                 "dense_week_frac": round(dense_week_frac, 4),
                 "tier_base": floor, "game_era": datetime.fromtimestamp(game_start, tz=timezone.utc).date().isoformat(),
                 "season_window": (f"{datetime.fromtimestamp(season_min, tz=timezone.utc).date()}→"
                                   f"{datetime.fromtimestamp(season_max, tz=timezone.utc).date()}") if season_min else None}

    targets_out = []
    for t, r in tgt_raw.items():
        ents = by_target[t]
        sig = {}
        # S1 burst
        s1 = norm(r["burst"], BURST50, BURST95) * W["burst"]
        sig["burst"] = [round(s1, 1), f'{r["burst_n"]} distinct accounts vouched within 10 min, {round(r["burst_lqf"] * 100)}% low-quality'] if r["burst_n"] else [0, "no qualifying burst"]
        # S2 recency: 0 below 10%, full at 40%
        s2 = clamp01((r["recent"] - 0.10) / 0.30) * W["recency"]
        sig["recency"] = [round(s2, 1), f'{round(r["recent"] * 100)}% of vouchers created after game start']
        # S3 clustering lift (log scale: 20x lift -> full)
        s3 = clamp01(math.log10(max(1.0, r["lift"])) / math.log10(20)) * W["clustering"]
        sig["clustering"] = [round(s3, 1), f'{r["cmax"]} accounts created in one {CLUSTER_DAYS}-day window ({r["lift"]:.0f}× expected)']
        # S4 rings, corroboration-discounted
        ring_recent = 0.0
        for e in ents:
            rd = rings.get(e.get("author_handle"))
            if rd: ring_recent = max(ring_recent, rd["recent_frac"])
        rr_frac = r["ring_frac"]
        s4 = norm(rr_frac, RING50, RING95) * (0.4 + 0.6 * ring_recent) * W["rings"]
        sig["rings"] = [round(s4, 1), f'{round(rr_frac * 100)}% of vouchers in co-vouch rings (ring recent-frac {round(ring_recent * 100)}%)']
        # S5 tiers
        s5 = (norm(r["floor"], FL50, FL95) + clamp01(r["kl"] / 2.0)) / 2 * W["tiers"]
        sig["tiers"] = [round(s5, 1), f'{round(r["floor"] * 100)}% minimum-tier vouches · tier-KL {r["kl"]:.2f}']
        # S6 templates
        s6 = norm(r["tpl"], TPL50, TPL95) * W["templates"]
        sig["templates"] = [round(s6, 1), f'{round(r["tpl"] * 100)}% on templates shared by >= {TEMPLATE_MIN_AUTHORS} authors']
        # S7 cosmetic, baselined
        s7 = (clamp01((r["defav"] - base_defav) / 0.5) + clamp01((r["digh"] - base_dig) / 0.5)) / 2 * W["cosmetic"]
        sig["cosmetic"] = [round(s7, 1), f'{round(r["defav"] * 100)}% default avatars · {round(r["digh"] * 100)}% digit-handles (base {round(base_defav * 100)}/{round(base_dig * 100)}%)']
        # reciprocity: contextual, can subtract up to 5 (organic mutual community)
        touts = {e["target"] for e in by_author.get(t, [])}
        recip = sum(1 for e in ents if e.get("author_handle") in touts) / r["n"]
        score = max(0.0, sum(v[0] for v in sig.values()) - 5.0 * clamp01(recip))
        # evidence payload
        worst = max(ents, key=lambda e: e["_ts"])  # placeholder replaced below
        tw = sorted(ents, key=lambda e: -abs(e.get("points") or 0))[:5]
        ev = {"floor_frac": round(r["floor"], 3), "recent_frac": round(r["recent"], 3),
              "recip_frac": round(recip, 3), "kl": round(r["kl"], 2),
              "worst_burst": {"n": r["burst_n"], "lowqual_frac": round(r["burst_lqf"], 2)},
              "cohorts": [], "rings": [{"n": rd["n"], "jaccard": rd["jaccard"],
                                        "sample": sorted(rd["members"])[:8]}
                                       for rd in ring_list if any(rd["members"] & {e.get("author_handle") for e in ents})][:3],
              "templates": [{"text": k[0][:80], "authors": len(v)}
                            for k, v in tpl_authors.items() if k[0] and k[1] == t and k in shared_tpl][:3],
              "tweets": [e.get("tweet_url") for e in tw if e.get("tweet_url")][:5]}
        targets_out.append({"h": t, "rank": (tmeta.get(t) or {}).get("rank"), "score": round(score, 1),
                            "vouches": r["n"], "sig": sig, "ev": ev})
    targets_out.sort(key=lambda x: -x["score"])

    # ---- voucher signals ------------------------------------------------
    vouchers_out = []
    for ah, ents in by_author.items():
        am = author_meta.get(ah, {})
        n = len(ents)
        if n < 3: continue
        created = am.get("created")
        sig = {}
        s1v = (VW["age"] if created and created / 1000.0 >= game_start
               else (VW["age"] / 2 if created and (min(e["_ts"] for e in ents) - created / 1000.0) < 30 * 86400 else 0))
        sig["age"] = [s1v, (datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat()
                            if created else "unknown") + " account creation"]
        rd = rings.get(ah)
        s2v = (norm(rd["n"] * rd["jaccard"], 5 * RING_MIN_JACCARD, 30 * RING_MIN_JACCARD) * VW["ring"]) if rd else 0
        sig["ring"] = [round(s2v, 1), f'ring of {rd["n"]} (jaccard {rd["jaccard"]})'] if rd else [0, "no ring"]
        mytpls = {(e["_tpl"], e["target"]) for e in ents if not e["_canon"]}
        sh = [k for k in mytpls if k in shared_tpl]
        s3v = VW["template"] if sh else 0
        sig["template"] = [s3v, f'shares template with {len(tpl_authors[sh[0]])}+ authors'] if sh else [0, "none"]
        s4v = VW["avatar"] if am.get("defav") else 0
        sig["avatar"] = [s4v, "default avatar" if s4v else "custom avatar"]
        days = {datetime.fromtimestamp(e["_ts"], tz=timezone.utc).date() for e in ents}
        s5v = VW["session"] if len(days) <= 1 else 0
        sig["session"] = [s5v, f'all {n} vouches on {len(days)} day(s)']
        s6v = VW["handle"] if digit_handle(ah) else 0
        sig["handle"] = [s6v, "digit-heavy handle" if s6v else "normal handle"]
        score = sum(v[0] for v in sig.values())
        hard = bool(s1v >= VW["age"]) or s4v or s3v  # hard evidence bits for the publication bar
        vouchers_out.append({"h": ah, "xid": am.get("xid"),
                             "created": datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat() if created else None,
                             "defav": bool(am.get("defav")), "score": round(score, 1), "vouches": n,
                             "targets": sorted({e["target"] for e in ents}),
                             "tweets": [e.get("tweet_url") for e in sorted(ents, key=lambda e: -e["_ts"]) if e.get("tweet_url")][:3],
                             "sig": sig, "hard": hard})
    vouchers_out.sort(key=lambda x: -x["score"])

    # ---- cross-link: who are the bots vouching FOR? ----------------------
    # enrichment both ways, display-only (never scored — voucher scores already
    # feed ring/burst signals, so wiring them back into target scores would be
    # circular). This is the "follow the beneficiary" view.
    t_score = {t["h"]: t["score"] for t in targets_out}
    t_rank = {t["h"]: t["rank"] for t in targets_out}
    v_score = {v["h"]: v["score"] for v in vouchers_out}
    BOT_EV_BAR = PUB_BAR_VOUCHER  # voucher counts as a "suspected bot" at the publication bar

    for v in vouchers_out:
        rich = []
        for e in by_author[v["h"]]:
            rich.append({"h": e["target"], "pts": e.get("points"),
                         "rank": t_rank.get(e["target"]),
                         "tscore": t_score.get(e["target"])})
        # heaviest vouches first — same ordering as the targets' "Vouches Received" view
        rich.sort(key=lambda r: -(r["pts"] or 0))
        v["targets"] = rich
        v["flagged_targets"] = sum(1 for r in rich if (r["tscore"] or 0) >= PUB_BAR_TARGET)

    for t in targets_out:
        ents = by_target[t["h"]]
        bots = sorted(((v_score.get(e.get("author_handle"), 0), e.get("author_handle"))
                       for e in ents), reverse=True)
        bot_v = [(s, h) for s, h in bots if s >= BOT_EV_BAR]
        t["ev"]["bots_n"] = len(bot_v)
        t["ev"]["bots_frac"] = round(len(bot_v) / max(1, t["vouches"]), 3)
        t["ev"]["bots"] = [{"h": h, "score": round(s, 1)} for s, h in bot_v[:8]]
        # heaviest vouches first — the "who sent these" view (top 8 senders by weight)
        t["ev"]["top_senders"] = sorted(
            ({"h": e.get("author_handle"), "pts": e.get("points"),
              "bs": v_score.get(e.get("author_handle"))} for e in ents),
            key=lambda r: -(r["pts"] or 0))[:8]

    # ---- anchors + null test + convergent validity ----------------------
    # anchors = top-ranked targets that are demonstrably old accounts. Their own
    # creation comes from author_meta (a target's snowflake appears whenever it
    # vouches another crawled target); leaderboard user_id is a UUID, not a snowflake.
    CUTOFF_2021 = parse_ts("2021-01-01T00:00:00Z")
    anchors = []
    for t in targets_out:
        cm = (author_meta.get(t["h"]) or {}).get("created")
        if cm and cm / 1000.0 < CUTOFF_2021 and (t.get("rank") or 10**9) <= 50:
            anchors.append({"h": t["h"], "rank": t["rank"], "score": t["score"]})
    anchors.sort(key=lambda x: -x["score"])

    null = None
    if a.null_test:
        # compare on the most bursty targets — that's where the signal must beat chance
        top_b = sorted(tgt_raw, key=lambda t: -tgt_raw[t]["burst"])[:300]
        real = [tgt_raw[t]["burst"] for t in top_b]
        vals = [burst_metric(by_target[t], shuffle=True)[0] for t in top_b]
        null = {"mean_real": round(sum(real) / len(real), 2), "mean_shuffled": round(sum(vals) / len(vals), 2),
                "p95_real": round(pct(real, 95), 2), "p95_shuffled": round(pct(vals, 95), 2),
                "max_real": round(max(real), 2), "max_shuffled": round(max(vals), 2)}
        print(f"null test (top-300 bursty): mean real {null['mean_real']} vs shuffled {null['mean_shuffled']} "
              f"| p95 real {null['p95_real']} vs shuffled {null['p95_shuffled']}", flush=True)

    # slash correlation (convergent validity) where target has slash data
    xs, ys = [], []
    for t in targets_out:
        if t["h"] in slashes_at:
            xs.append(len(slashes_at[t["h"]])); ys.append(t["score"])
    if len(xs) > 10:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
        corr = cov / den if den else 0
    else:
        corr = None

    full = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(), "weights": W, "vweights": VW,
            "baselines": baselines, "min_vouches": MIN_VOUCHES,
            "pub_bar_targets": PUB_BAR_TARGET, "pub_bar_vouchers": PUB_BAR_VOUCHER,
            "counts": {"targets": len(targets_out), "vouchers": len(vouchers_out),
                       "rings": len(ring_list), "authors": len(by_author), "vouches": len(vouches)},
            "anchor_check": anchors[:10], "null_test": null, "slash_score_corr": round(corr, 3) if corr is not None else None,
            "reviewed": False,
        },
        "targets": targets_out, "vouchers": vouchers_out,
        "rings": [{"n": r["n"], "jaccard": r["jaccard"], "recent_frac": round(r["recent_frac"], 2),
                   "members": sorted(r["members"])[:40]} for r in ring_list[:50]],
    }
    json.dump(full, open(OUT_F, "w"), separators=(",", ":"))
    print(f"wrote {OUT_F}: {len(targets_out)} targets, {len(vouchers_out)} voucher candidates", flush=True)
    write_report(full, corr)

def write_report(full, corr):
    os.makedirs(REPORT_DIR, exist_ok=True)
    m = full["meta"]
    rows_t = full["targets"][:100]
    NAV = ('<p class="nav"><a href="#targets">① Farmed targets (Vouches Received)</a>'
           '<a href="#vouchers">② Likely bots (Vouched For)</a>'
           '<a href="#rings">③ Rings</a><a href="#cal">④ Calibration</a></p>')
    html = [f"""<!doctype html><html><head><meta charset="utf-8"><title>Bot Watch dry-run</title>
<style>body{{font-family:ui-monospace,monospace;background:#0e1512;color:#ece5d3;margin:24px;line-height:1.5}}
.tw{{overflow-x:auto;max-width:100%}}table{{border-collapse:collapse;margin:16px 0}}td,th{{border:1px solid #2a3a30;padding:6px 10px;font-size:13px;text-align:left;white-space:normal}}
th{{background:#16211a;white-space:nowrap}}.hi{{color:#d0685c;font-weight:700}}.mid{{color:#d9a94e}}a{{color:#9ccf97}}
.small{{color:#7b8a7e;font-size:12px}}h2{{border-bottom:1px solid #2a3a30;padding-bottom:6px}}
.nav{{margin:8px 0 20px}}.nav a{{margin-right:14px}}</style></head><body>
<h1>Bot Watch — dry-run report</h1>
<p class="small">generated {m['generated_at']} · {m['counts']['vouches']} vouches · {m['counts']['authors']} authors ·
{m['counts']['rings']} rings · anchor max {max((a['score'] for a in m['anchor_check']), default=0)} ·
slash/score corr {m['slash_score_corr']} · null test {m['null_test']}</p>
{NAV}
<h2 id="targets">Top 100 farmed-target candidates</h2>
<div class="tw"><table><tr><th>#</th><th>score</th><th>handle</th><th>rank</th><th>Vouches Received</th><th>top signals</th><th>evidence</th></tr>"""]
    for i, t in enumerate(rows_t, 1):
        top = sorted(t["sig"].items(), key=lambda kv: -kv[1][0])[:3]
        sigs = "; ".join(f"{k} {v[0]} ({v[1]})" for k, v in top if v[0] > 0)
        ev = t["ev"]
        evs = f"floor {ev['floor_frac']:.0%} · recent {ev['recent_frac']:.0%} · recip {ev['recip_frac']:.0%}"
        cls = "hi" if t["score"] >= 70 else "mid" if t["score"] >= 55 else ""
        # Vouches Received: count + suspected-bot share + heaviest senders (weight order)
        snd = ev.get("top_senders") or []
        parts = []
        for r in snd:
            nm = f'<a href="https://x.com/{r["h"]}">@{r["h"]}</a>'
            if (r.get("bs") or 0) >= m["pub_bar_vouchers"]:
                nm = f'<span class="hi">{nm}</span>'
            parts.append(f'{nm} +{round(r["pts"] or 0):,}')
        more = t["vouches"] - len(snd)
        sus = (f' · <span class="hi">{ev["bots_frac"]:.0%} suspected bots</span>'
               if ev.get("bots_n") else "")
        recv_cell = (f'<b>{t["vouches"]}</b> vouches{sus}<br/>' + " ".join(parts)
                     + (f' <span class="mid">+{more} more</span>' if more > 0 else ""))
        html.append(f'<tr><td>{i}</td><td class="{cls}">{t["score"]}</td><td><a href="https://x.com/{t["h"]}">@{t["h"]}</a></td>'
                    f'<td>{t["rank"]}</td><td class="small">{recv_cell}</td><td>{sigs}</td><td class="small">{evs}</td></tr>')
    html.append("</table></div>" + NAV +
                "<h2 id=\"vouchers\">Top 100 voucher candidates — likely bots, and who they vouched for</h2>"
                "<div class=\"tw\"><table><tr><th>#</th><th>score</th><th>handle</th><th>created</th><th>vouches</th><th>signals</th><th>Vouched For</th></tr>")
    for i, v in enumerate(full["vouchers"][:100], 1):
        top = sorted(v["sig"].items(), key=lambda kv: -kv[1][0])[:4]
        sigs = "; ".join(f"{k} {x[0]}" for k, x in top if x[0] > 0)
        cls = "hi" if v["score"] >= 70 else "mid" if v["score"] >= 60 else ""
        # Vouched For: every account this bot vouched (<= supply cap), heaviest first
        tgt_cell = " ".join(
            (f'<a href="https://x.com/{r["h"]}"><span class="hi">@{r["h"]}</span></a>'
             f'<span class="hi">(!{round(r["tscore"])})</span>' if (r.get("tscore") or 0) >= m["pub_bar_targets"]
             else f'<a href="https://x.com/{r["h"]}">@{r["h"]}</a>')
            + f' +{round(r.get("pts") or 0):,}'
            for r in (v.get("targets") or []))
        html.append(f'<tr><td>{i}</td><td class="{cls}">{v["score"]}</td><td><a href="https://x.com/{v["h"]}">@{v["h"]}</a></td>'
                    f'<td>{v["created"]}</td><td>{v["vouches"]}</td><td class="small">{sigs}</td>'
                    f'<td class="small">{tgt_cell}</td></tr>')
    html.append(f"""</table></div>
{NAV}
<h2 id="rings">Largest rings</h2><div class="tw"><table><tr><th>n</th><th>jaccard</th><th>recent</th><th>members</th></tr>""")
    for r in full["rings"][:20]:
        html.append(f'<tr><td>{r["n"]}</td><td>{r["jaccard"]}</td><td>{r["recent_frac"]:.0%}</td>'
                    f'<td class="small">{" ".join("@" + m for m in r["members"][:20])}</td></tr>')
    html.append("</table></div><h2 id=\"cal\">Calibration</h2><pre>" + json.dumps(
        {"baselines": m["baselines"], "weights": m["weights"], "vweights": m["vweights"],
         "anchors": m["anchor_check"], "null_test": m["null_test"], "slash_corr": m["slash_score_corr"]},
        indent=1) + "</pre></body></html>")
    open(os.path.join(REPORT_DIR, "bots.html"), "w").write("\n".join(html))

    with open(os.path.join(REPORT_DIR, "bots.csv"), "w") as f:
        f.write("handle,rank,score,vouches,")
        f.write(",".join(k + "_pts" for k in full["meta"]["weights"]) + ",floor_frac,recent_frac,recip_frac,kl,bots_n,bots_frac\n")
        for t in full["targets"]:
            f.write(f'{t["h"]},{t["rank"]},{t["score"]},{t["vouches"]},')
            f.write(",".join(str(t["sig"].get(k, [0])[0]) for k in full["meta"]["weights"]))
            ev = t["ev"]
            f.write(f',{ev["floor_frac"]},{ev["recent_frac"]},{ev["recip_frac"]},{ev["kl"]},'
                    f'{ev.get("bots_n", 0)},{ev.get("bots_frac", 0)}\n')
    with open(os.path.join(REPORT_DIR, "bots_vouchers.csv"), "w") as f:
        f.write("handle,score,created,vouches,flagged_targets,vouched_for\n")
        for v in full["vouchers"]:
            tg = " ".join((f'{r["h"]}!{round(r["tscore"])}' if (r.get("tscore") or 0) >= full["meta"]["pub_bar_targets"]
                           else r["h"]) for r in (v.get("targets") or []))
            f.write(f'{v["h"]},{v["score"]},{v["created"]},{v["vouches"]},{v.get("flagged_targets", 0)},"{tg}"\n')
    print(f"report: {REPORT_DIR}/bots.html + bots.csv + bots_vouchers.csv", flush=True)

if __name__ == "__main__":
    main()
