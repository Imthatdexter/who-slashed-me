// Global activity feed proxy — recent vouches/slashes across the whole event.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const URL_FEED = "https://api.commonsmade.com/game/events/genesis/feed?sort=latest&limit=100";
let cached = { at: 0, data: null };
const TTL = 20_000;

export async function GET() {
  if (cached.data && Date.now() - cached.at < TTL) {
    return json({ entries: cached.data, cached: true });
  }
  try {
    const r = await fetch(URL_FEED, { headers: { "User-Agent": "who-slashed-me" }, cache: "no-store" });
    if (!r.ok) return json({ error: "upstream_" + r.status, entries: [] }, 502);
    const d = await r.json();
    const entries = (d.entries || []).map((e) => ({
      kind: e.kind,
      handle: e.author_handle,
      avatar: e.author_avatar_url || null,
      target: (e.target || {}).x_handle || null,
      points: Math.round(e.points || 0),
      text: e.tweet_text || "",
      url: e.tweet_url || null,
      ts: e.tweet_created_at || null,
    }));
    cached = { at: Date.now(), data: entries };
    return json({ entries, cached: false });
  } catch {
    return json({ error: "fetch_failed", entries: [] }, 502);
  }
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
