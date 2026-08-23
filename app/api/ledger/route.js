// On-demand single-handle proxy to the Commons ledger — matches who-vouched-me's
// method: fetch ONE account when asked, so we never bulk-crawl / trip the rate limit.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const BASE = "https://api.commonsmade.com/game/events/genesis/targets";
const cache = new Map(); // handle -> { at, data }
const TTL = 60_000; // 60s per-handle cache

export async function GET(req) {
  const url = new URL(req.url);
  const raw = (url.searchParams.get("handle") || "").trim().replace(/^@/, "");
  if (!raw || !/^[A-Za-z0-9_]{1,30}$/.test(raw)) {
    return json({ error: "Enter a valid X handle." }, 400);
  }
  const key = raw.toLowerCase();
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < TTL) {
    return json({ ...hit.data, cached: true });
  }
  try {
    const r = await fetch(`${BASE}/${encodeURIComponent(raw)}/ledger`, {
      headers: { "User-Agent": "who-slashed-me" },
      cache: "no-store",
    });
    // 404 = valid X user but not in the event; 422 = unknown/invalid X handle
    if (r.status === 404 || r.status === 422) return json({ error: "not_found", handle: raw }, 404);
    if (r.status === 429) return json({ error: "rate_limited" }, 429);
    if (!r.ok) return json({ error: "upstream_" + r.status }, 502);
    const d = await r.json();
    const entries = Array.isArray(d.entries) ? d.entries : [];
    let sN = 0, sPts = 0, vN = 0, vPts = 0;
    for (const e of entries) {
      const p = Math.abs(e.points || 0);
      if (e.kind === "slash") { sN++; sPts += p; }
      else if (e.kind === "vouch") { vN++; vPts += p; }
    }
    // most recent activity first, compact shape for the feed panel
    const feed = entries
      .slice()
      .sort((a, b) => (b.tweet_created_at || "").localeCompare(a.tweet_created_at || ""))
      .slice(0, 60)
      .map((e) => ({
        kind: e.kind,
        handle: e.author_handle,
        avatar: e.author_avatar_url || null,
        points: Math.round(e.points || 0),
        text: e.tweet_text || "",
        url: e.tweet_url || null,
        ts: e.tweet_created_at || null,
      }));
    // proper pfp from the leaderboard search index (ledger itself has none)
    let avatar = null;
    try {
      const sr = await fetch(
        `https://api.commonsmade.com/game/events/genesis/leaderboard/search?q=${encodeURIComponent(raw)}&limit=5`,
        { headers: { "User-Agent": "who-slashed-me" }, cache: "no-store" }
      );
      if (sr.ok) {
        const sd = await sr.json();
        const list = sd.entries || sd || [];
        const hit = list.find((e) => (e.x_handle || "").toLowerCase() === key) || list[0];
        avatar = hit?.avatar_url || null;
      }
    } catch {}
    const data = {
      handle: d.x_handle || raw,
      display: d.display || null,
      avatar,
      commonsRank: d.rank ?? null,
      slashes: sN,
      slashPoints: Math.round(sPts),
      vouches: vN,
      vouchPoints: Math.round(vPts),
      netPoints: Math.round(d.total_points ?? vPts - sPts),
      feed,
      updatedAt: new Date().toISOString(),
      cached: false,
    };
    cache.set(key, { at: Date.now(), data });
    return json(data);
  } catch (e) {
    return json({ error: "fetch_failed" }, 502);
  }
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
