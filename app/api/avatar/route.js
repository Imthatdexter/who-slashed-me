// Same-origin avatar proxy so the download-card canvas isn't cross-origin tainted.
// Resolves the account's real pfp from the Commons index, falls back to unavatar.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function realPfp(h) {
  try {
    const r = await fetch(
      `https://api.commonsmade.com/game/events/genesis/leaderboard/search?q=${encodeURIComponent(h)}&limit=5`,
      { headers: { "User-Agent": "who-slashed-me" } }
    );
    if (!r.ok) return null;
    const d = await r.json();
    const list = d.entries || d || [];
    const hit = list.find((e) => (e.x_handle || "").toLowerCase() === h.toLowerCase()) || list[0];
    return hit?.avatar_url || null;
  } catch { return null; }
}

export async function GET(req) {
  const u = new URL(req.url);
  const h = (u.searchParams.get("handle") || "").replace(/^@/, "");
  if (!/^[A-Za-z0-9_]{1,30}$/.test(h)) return new Response("bad handle", { status: 400 });
  let src = (await realPfp(h)) || `https://unavatar.io/x/${encodeURIComponent(h)}`;
  // upgrade Twitter's 48px _normal to 400x400 for a crisp download card
  src = src.replace(/_normal\.(jpg|jpeg|png|gif|webp)/i, "_400x400.$1");
  try {
    const r = await fetch(src, { headers: { "User-Agent": "who-slashed-me" } });
    if (!r.ok) return new Response("not found", { status: 404 });
    const buf = await r.arrayBuffer();
    return new Response(buf, {
      status: 200,
      headers: {
        "content-type": r.headers.get("content-type") || "image/jpeg",
        "cache-control": "public, max-age=86400",
        "access-control-allow-origin": "*",
      },
    });
  } catch {
    return new Response("error", { status: 502 });
  }
}
