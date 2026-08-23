"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import BOARDS from "../lib/boards.json";
import BOTS from "../lib/bots.json";

const M = BOARDS.meta;
const BM = BOTS.meta;
const tier = (s) => (s >= 70 ? "coordinated vouch activity" : s >= 55 ? "suspicious pattern" : "low signal");
const tierCls = (s) => (s >= 70 ? "thi" : s >= 55 ? "tmid" : "tlo");
const fmt = (n) => (n ?? 0).toLocaleString("en-US");
const kfmt = (n) => {
  const a = Math.abs(n);
  if (a >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
  if (a >= 1e3) return Math.round(n / 1e3) + "K";
  return String(n);
};
const xurl = (h) => "https://x.com/" + encodeURIComponent(h);
const avSrc = (a) => (a ? (a.startsWith("http") ? a : M.avpfx + a) : null);
const bigA = (u) => (u ? u.replace(/_normal\.(jpg|jpeg|png|gif|webp)/i, "_400x400.$1") : u);
const pct = (rank, total) => Math.max(1, Math.min(99, Math.round((1 - (rank - 1) / total) * 100)));
const recvIdx = new Map(BOARDS.received.map((r, i) => [r[0].toLowerCase(), i]));
const givenIdx = new Map(BOARDS.given.map((r, i) => [r[0].toLowerCase(), i]));
const botsTargetIdx = new Map(BOTS.targets.map((r) => [r.h.toLowerCase(), r]));
const botsVoucherIdx = new Map(BOTS.vouchers.map((r) => [r.h.toLowerCase(), r]));
const HANDLE_RE = /^[A-Za-z0-9_]{2,30}$/;

function ago(ts) {
  if (!ts) return "";
  const s = Math.max(0, (Date.now() - Date.parse(ts)) / 1000);
  if (s < 60) return Math.floor(s) + "s";
  if (s < 3600) return Math.floor(s / 60) + "m";
  if (s < 86400) return Math.floor(s / 3600) + "h";
  return Math.floor(s / 86400) + "d";
}

const AV = { row: ["av", "avph"], feed: ["av fav", "avph fav"], big: ["pbig", "pbigph"] };
function Avatar({ handle, src, size = "row" }) {
  const [err, setErr] = useState(false);
  const [imgc, phc] = AV[size];
  const url = src || (handle ? `https://unavatar.io/x/${encodeURIComponent(handle)}` : null);
  if (!url || err) return <span className={phc}>{(handle || "?")[0]?.toUpperCase()}</span>;
  return <img className={imgc} src={url} alt="" loading={size === "big" ? "eager" : "lazy"}
              referrerPolicy="no-referrer" onError={() => setErr(true)} />;
}

/* ---------- shareable stat card (canvas → PNG/JPEG) ---------- */
const C = { bg: "#0e1512", bg2: "#101a14", cream: "#ece5d3", dim: "#c9c3b2",
  muted: "#7b8a7e", faint: "#5c6a60", green: "#9ccf97", neg: "#d0685c", line: "rgba(233,226,205,.14)" };

function rr(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function loadImg(src) {
  return new Promise((res) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => res(img);
    img.onerror = () => res(null);
    img.src = src;
  });
}

async function downloadCard(d, slashRank, format, setBusy) {
  try {
    setBusy(true);
    // make sure the embedded fonts are ready before painting to canvas
    if (document.fonts) {
      await Promise.all([
        document.fonts.load("900 120px 'Source Serif 4'"),
        document.fonts.load("600 60px 'Source Serif 4'"),
        document.fonts.load("400 34px 'Source Serif 4'"),
        document.fonts.load("600 26px 'Source Code Pro'"),
      ]).catch(() => {});
    }
    const W = 1080, H = 1350, cx = W / 2;
    const cv = document.createElement("canvas");
    cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d");

    // ground
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, C.bg2); g.addColorStop(1, C.bg);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const rad = ctx.createRadialGradient(cx, -80, 60, cx, -80, 720);
    rad.addColorStop(0, "rgba(30,50,36,.55)"); rad.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rad; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = C.line; ctx.lineWidth = 2; rr(ctx, 24, 24, W - 48, H - 48, 28); ctx.stroke();

    // header
    ctx.textBaseline = "alphabetic";
    ctx.font = "600 26px 'Source Code Pro'";
    ctx.textAlign = "left"; ctx.fillStyle = C.green;
    ctx.fillText("COMMONS", 70, 96);
    ctx.textAlign = "right"; ctx.fillStyle = C.muted;
    ctx.fillText("SLASH REGISTRY", W - 70, 96);

    // avatar
    const AV = 380, ay = 150;
    const img = await loadImg(`/api/avatar?handle=${encodeURIComponent(d.handle)}`);
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, ay + AV / 2, AV / 2, 0, Math.PI * 2); ctx.closePath(); ctx.clip();
    if (img) ctx.drawImage(img, cx - AV / 2, ay, AV, AV);
    else { ctx.fillStyle = "#1b2a20"; ctx.fillRect(cx - AV / 2, ay, AV, AV);
      ctx.fillStyle = C.faint; ctx.font = "900 200px 'Source Serif 4'"; ctx.textAlign = "center";
      ctx.fillText((d.handle[0] || "?").toUpperCase(), cx, ay + AV / 2 + 70); }
    ctx.restore();
    ctx.strokeStyle = C.line; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(cx, ay + AV / 2, AV / 2, 0, Math.PI * 2); ctx.stroke();

    // handle + subtitle
    ctx.textAlign = "center";
    ctx.fillStyle = C.cream; ctx.font = "700 72px 'Source Serif 4'";
    ctx.fillText("@" + d.handle, cx, 660);
    ctx.fillStyle = C.green; ctx.font = "400 40px 'Source Serif 4'";
    ctx.fillText(slashRank ? `#${slashRank} most slashed` : `slashed ${fmt(d.slashes)}×`, cx, 716);

    // stat grid 2x2
    const stats = [
      ["Slashes taken", fmt(d.slashes), C.neg],
      ["Rep burned", "−" + kfmt(d.slashPoints), C.neg],
      ["Slash rank", slashRank ? "#" + slashRank : "—", C.green],
      ["Leaderboard", "#" + fmt(d.commonsRank), C.cream],
    ];
    const gx = 70, gy = 800, gw = (W - 140 - 24) / 2, gh = 190, gap = 24;
    stats.forEach((s, i) => {
      const x = gx + (i % 2) * (gw + gap), y = gy + Math.floor(i / 2) * (gh + gap);
      ctx.fillStyle = "rgba(255,255,255,.03)"; rr(ctx, x, y, gw, gh, 18); ctx.fill();
      ctx.strokeStyle = C.line; ctx.lineWidth = 1.5; rr(ctx, x, y, gw, gh, 18); ctx.stroke();
      ctx.textAlign = "left";
      ctx.fillStyle = s[2]; ctx.font = "700 76px 'Source Serif 4'";
      ctx.fillText(s[1], x + 34, y + 108);
      ctx.fillStyle = C.muted; ctx.font = "600 24px 'Source Code Pro'";
      ctx.fillText(s[0].toUpperCase(), x + 34, y + 150);
    });

    // footer
    ctx.textAlign = "center"; ctx.fillStyle = C.faint; ctx.font = "600 26px 'Source Code Pro'";
    ctx.fillText("WHO-SLASHED-ME.VERCEL.APP", cx, H - 70);

    const mime = format === "jpeg" ? "image/jpeg" : "image/png";
    const ext = format === "jpeg" ? "jpg" : "png";
    cv.toBlob((blob) => {
      if (!blob) { setBusy(false); return; }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `slash-${d.handle}.${ext}`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      setBusy(false);
    }, mime, 0.95);
  } catch {
    setBusy(false);
  }
}

/* ---------- bot-watch evidence card (canvas → PNG) ---------- */
async function downloadBotCard(row, live, format, setBusy) {
  try {
    setBusy(true);
    if (document.fonts) {
      await Promise.all([
        document.fonts.load("900 120px 'Source Serif 4'"),
        document.fonts.load("600 60px 'Source Serif 4'"),
        document.fonts.load("400 34px 'Source Serif 4'"),
        document.fonts.load("600 26px 'Source Code Pro'"),
      ]).catch(() => {});
    }
    const W = 1080, H = 1350, cx = W / 2;
    const cv = document.createElement("canvas");
    cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d");

    // ground — same language as the slash card, amber accent instead of green
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, C.bg2); g.addColorStop(1, C.bg);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    const rad = ctx.createRadialGradient(cx, -80, 60, cx, -80, 720);
    rad.addColorStop(0, "rgba(50,42,22,.55)"); rad.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = rad; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = C.line; ctx.lineWidth = 2; rr(ctx, 24, 24, W - 48, H - 48, 28); ctx.stroke();

    // header
    ctx.textBaseline = "alphabetic";
    ctx.font = "600 26px 'Source Code Pro'";
    ctx.textAlign = "left"; ctx.fillStyle = "#d9a94e";
    ctx.fillText("COMMONS", 70, 96);
    ctx.textAlign = "right"; ctx.fillStyle = C.muted;
    ctx.fillText("BOT WATCH", W - 70, 96);

    // avatar
    const AV = 340, ay = 150;
    const img = await loadImg(`/api/avatar?handle=${encodeURIComponent(row.h)}`);
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, ay + AV / 2, AV / 2, 0, Math.PI * 2); ctx.closePath(); ctx.clip();
    if (img) ctx.drawImage(img, cx - AV / 2, ay, AV, AV);
    else { ctx.fillStyle = "#2a2418"; ctx.fillRect(cx - AV / 2, ay, AV, AV);
      ctx.fillStyle = C.faint; ctx.font = "900 180px 'Source Serif 4'"; ctx.textAlign = "center";
      ctx.fillText((row.h[0] || "?").toUpperCase(), cx, ay + AV / 2 + 64); }
    ctx.restore();
    ctx.strokeStyle = C.line; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(cx, ay + AV / 2, AV / 2, 0, Math.PI * 2); ctx.stroke();

    // handle + tier subtitle
    ctx.textAlign = "center";
    ctx.fillStyle = C.cream; ctx.font = "700 68px 'Source Serif 4'";
    ctx.fillText("@" + row.h, cx, 630);
    ctx.fillStyle = "#d9a94e"; ctx.font = "400 36px 'Source Serif 4'";
    ctx.fillText(`${tier(row.score)} — ${row.score}/100`, cx, 682);

    // stat grid 2x2
    const ev = row.ev || {};
    const pctf = (x) => (x == null ? "—" : Math.round(x * 100) + "%");
    const stats = [
      ["Vouches", fmt(row.vouches), C.cream],
      ["Min-tier authors", pctf(ev.floor_frac), "#d0685c"],
      ["New accounts", pctf(ev.recent_frac), "#d0685c"],
      ["10-min burst", ev.worst_burst?.n ? `${ev.worst_burst.n} accts` : "—", "#d9a94e"],
    ];
    const gx = 70, gy = 760, gw = (W - 140 - 24) / 2, gh = 170, gap = 24;
    stats.forEach((s, i) => {
      const x = gx + (i % 2) * (gw + gap), y = gy + Math.floor(i / 2) * (gh + gap);
      ctx.fillStyle = "rgba(255,255,255,.03)"; rr(ctx, x, y, gw, gh, 18); ctx.fill();
      ctx.strokeStyle = C.line; ctx.lineWidth = 1.5; rr(ctx, x, y, gw, gh, 18); ctx.stroke();
      ctx.textAlign = "left";
      ctx.fillStyle = s[2]; ctx.font = "700 64px 'Source Serif 4'";
      ctx.fillText(s[1], x + 34, y + 98);
      ctx.fillStyle = C.muted; ctx.font = "600 22px 'Source Code Pro'";
      ctx.fillText(s[0].toUpperCase(), x + 34, y + 136);
    });

    // top evidence bullets
    const bullets = Object.values(row.sig || {})
      .sort((a, b) => b[0] - a[0]).filter((v) => v[0] > 0).slice(0, 3)
      .map((v) => v[1]);
    ctx.textAlign = "left"; ctx.fillStyle = C.dim; ctx.font = "400 30px 'Source Serif 4'";
    bullets.forEach((b, i) => {
      const y = 1130 + i * 44;
      ctx.fillStyle = "#d9a94e"; ctx.fillText("·", 90, y);
      ctx.fillStyle = C.dim; ctx.fillText(b.slice(0, 92), 112, y);
    });

    // footer
    ctx.textAlign = "center"; ctx.fillStyle = C.faint; ctx.font = "600 24px 'Source Code Pro'";
    ctx.fillText("ANOMALY INDICATORS · NOT PROOF · WHO-SLASHED-ME.VERCEL.APP", cx, H - 62);

    const mime = format === "jpeg" ? "image/jpeg" : "image/png";
    const ext = format === "jpeg" ? "jpg" : "png";
    cv.toBlob((blob) => {
      if (!blob) { setBusy(false); return; }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `bot-watch-${row.h}.${ext}`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      setBusy(false);
    }, mime, 0.95);
  } catch {
    setBusy(false);
  }
}

function useCountdown(iso) {
  const [s, setS] = useState({ txt: "--", closed: false });
  useEffect(() => {
    const snap = Date.parse(iso);
    const tick = () => {
      const d = snap - Date.now();
      if (d <= 0) return setS({ txt: "closed", closed: true });
      const day = Math.floor(d / 864e5), h = Math.floor((d % 864e5) / 36e5),
        m = Math.floor((d % 36e5) / 6e4), sec = Math.floor((d % 6e4) / 1e3);
      const p = (x) => String(x).padStart(2, "0");
      setS({ txt: `${day}d ${p(h)}:${p(m)}:${p(sec)}`, closed: false });
    };
    tick(); const id = setInterval(tick, 1000); return () => clearInterval(id);
  }, [iso]);
  return s;
}

export default function Page() {
  const cd = useCountdown(M.snapshot);
  const [tab, setTab] = useState("recv"); // recv | given | bots
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(BOARDS.received[0][0]); // selected account for profile + feed
  const [live, setLive] = useState(null); // ledger result for `sel`
  const [givenSort, setGivenSort] = useState("used");
  const [maxedOnly, setMaxedOnly] = useState(false);
  const [botView, setBotView] = useState("targets"); // targets | vouchers
  const [botSel, setBotSel] = useState(null); // selected Bot Watch row

  // deep link ?handle= — selects (highlights) the account, doesn't filter the board
  useEffect(() => {
    const h = new URLSearchParams(window.location.search).get("handle");
    const clean = (h || "").replace(/^@/, "");
    if (clean && HANDLE_RE.test(clean)) setSel(clean);
  }, []);

  // fetch ledger whenever selection changes
  useEffect(() => {
    if (!sel || !HANDLE_RE.test(sel)) return;
    let alive = true;
    setLive({ loading: true, handle: sel });
    fetch(`/api/ledger?handle=${encodeURIComponent(sel)}`)
      .then((r) => r.json())
      .then((d) => { if (alive) setLive(d.error ? { error: d.error, handle: sel } : { data: d }); })
      .catch(() => alive && setLive({ error: "fetch_failed", handle: sel }));
    return () => { alive = false; };
  }, [sel]);

  // search box → filter + (if a full valid handle) select it
  const onSearch = useCallback((v) => {
    setQ(v);
    const h = v.trim().replace(/^@/, "");
    if (HANDLE_RE.test(h)) setSel(h);
  }, []);

  const pick = useCallback((h) => { setSel(h); setQ(""); }, []);

  // cross-navigation between the two Bot Watch boards: follow the bot -> who it
  // vouched for, or the farmed target -> which suspected bots vouched it
  const botJump = useCallback((view, handle) => {
    const idx = view === "vouchers" ? botsVoucherIdx : botsTargetIdx;
    setBotView(view);
    setSel(handle);
    setBotSel(idx.get(handle.toLowerCase()) || null);
  }, []);

  return (
    <div className="app">
      <header className="top">
        <div className="top-left">
          <span className="big">Top 1,000 split the airdrop</span>
          <span className="cd">{cd.closed ? "snapshot closed" : cd.txt}</span>
          <span className="cd">live · commons ledger</span>
        </div>
        <div className="top-center">
          <div className="kicker">commons</div>
          <div className="title">{tab === "bots" ? "BOT WATCH" : "SLASH"}</div>
        </div>
        <div className="top-right" aria-hidden="true" />
      </header>

      <div className="hero">
        <div className="tagline">{tab === "bots" ? "The vouch anomaly board" : "The slash registry"}</div>
        <div className="howto">{tab === "bots"
          ? <>Vouching patterns that look farmed — timing bursts, fresh-account swarms, duplicate templates. <b>Anomaly indicators, not proof.</b> <a href="/method" style={{ color: "var(--green)" }}>How scoring works</a></>
          : <>Who took the most damage — and who spent their slashes. Tag <b>@commonsmade + username + slash</b> to throw one.</>}</div>
      </div>

      <div className="main">
        <ProfileCard live={live} tab={tab} />
        {tab === "bots" ? (
          <BotBoard
            setTab={setTab} q={q} onSearch={onSearch} sel={sel}
            botView={botView} setBotView={setBotView}
            onPick={(row) => { setBotSel(row); pick(row.h); }}
          />
        ) : (
          <Board
            tab={tab} setTab={setTab} q={q} onSearch={onSearch} sel={sel} pick={pick}
            givenSort={givenSort} setGivenSort={setGivenSort} maxedOnly={maxedOnly} setMaxedOnly={setMaxedOnly}
          />
        )}
        {tab === "bots"
          ? <BotDetail row={botSel} view={botView} live={live} onJump={botJump} />
          : <FeedPanel sel={sel} live={live} />}
      </div>

      <footer className="foot">
        <b>Coverage:</b> {tab === "bots"
          ? <>Bot Watch covers the top 2,500 crawled accounts of the reward zone. Scores are anomaly indicators from public ledger data — <b>not proof of automation</b>. See <a href="/method" style={{ color: "var(--green)" }}>the method</a>.</>
          : <>{M.coverage} Ranked boards are precomputed; any account resolves live from the Commons ledger.</>} Unofficial · built on the public Commons API.
      </footer>
    </div>
  );
}

/* ---------------- Profile card (left) ---------------- */
function ProfileCard({ live, tab }) {
  const [busy, setBusy] = useState(false);
  const d = live?.data;
  const handle = d?.handle || live?.handle;
  const recvRow = handle ? BOARDS.received[recvIdx.get(handle.toLowerCase())] : null;
  const giveRow = handle ? BOARDS.given[givenIdx.get(handle.toLowerCase())] : null;
  const slashRank = recvRow?.[3] ?? null;
  const bigAv = bigA(d?.avatar || avSrc(recvRow?.[5]) || avSrc(giveRow?.[4]));

  return (
    <aside className="profile">
      <div className="pname">{handle ? <a href={xurl(handle)} target="_blank" rel="noopener">@{handle}</a> : " "}</div>
      <a className="pcard" href={handle ? xurl(handle) : undefined} target="_blank" rel="noopener" title={handle ? `Open @${handle} on X` : undefined}>
        {handle ? <Avatar handle={handle} src={bigAv} size="big" /> : <div className="prompt">Search or tap an account to see its slash card.</div>}
      </a>

      {d && (
        <>
          <div className="pstats">
            <div className="pstat neg"><div className="v">{fmt(d.slashes)}</div><div className="k lbl">Slashes taken</div></div>
            <div className="pstat neg"><div className="v">−{kfmt(d.slashPoints)}</div><div className="k lbl">Rep burned</div></div>
            <div className="pstat rank"><div className="v">{slashRank ? "#" + slashRank : "—"}</div><div className="k lbl">Slash rank</div></div>
            <div className="pstat"><div className="v">#{fmt(d.commonsRank)}</div><div className="k lbl">Leaderboard</div></div>
          </div>
          <div className="pacts">
            <button className="pact" disabled={busy} onClick={() => downloadCard(d, slashRank, "png", setBusy)}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 21h16"/></svg>
              {busy ? "Rendering…" : "PNG"}
            </button>
            <button className="pact" disabled={busy} onClick={() => downloadCard(d, slashRank, "jpeg", setBusy)}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 21h16"/></svg>
              {busy ? "Rendering…" : "JPEG"}
            </button>
          </div>
        </>
      )}
      {live?.loading && <div className="pstats"><div className="pstat"><div className="v">···</div><div className="k lbl">loading</div></div></div>}
      {live?.error && <div className="pstats"><div className="pstat"><div className="v" style={{ fontSize: 15 }}>{live.error === "not_found" ? "Not in the game" : "Unavailable"}</div><div className="k lbl">@{live.handle}</div></div></div>}
    </aside>
  );
}

/* ---------------- Leaderboard (center) ---------------- */
function Board({ tab, setTab, q, onSearch, sel, pick, givenSort, setGivenSort, maxedOnly, setMaxedOnly }) {
  const ql = q.trim().toLowerCase();
  const isRecv = tab === "recv";

  const rows = useMemo(() => {
    if (isRecv) {
      const src = BOARDS.received;
      return ql ? src.filter((r) => r[0].toLowerCase().includes(ql)).slice(0, 150) : src.slice(0, 100);
    }
    let a = BOARDS.given.slice();
    if (maxedOnly) a = a.filter((r) => r[1] >= M.cap);
    if (givenSort === "dmg") a.sort((x, y) => y[2] - x[2]);
    return ql ? a.filter((r) => r[0].toLowerCase().includes(ql)).slice(0, 150) : a.slice(0, 100);
  }, [isRecv, ql, givenSort, maxedOnly]);

  return (
    <section className="board">
      <div className="btabs">
        <button className="btab" aria-selected={isRecv} onClick={() => setTab("recv")}>Most slashed<span className="u" /></button>
        <button className="btab" aria-selected={!isRecv} onClick={() => setTab("given")}>Slashers<span className="u" /></button>
        <button className="btab" aria-selected={false} onClick={() => setTab("bots")}>Bot Watch<span className="u" /></button>
        {!isRecv && (
          <span style={{ marginLeft: "auto", display: "flex", gap: 14, alignItems: "center" }}>
            <button className="btab" style={{ fontSize: 13 }} aria-selected={givenSort === "used"} onClick={() => setGivenSort("used")}>Slashes used<span className="u" /></button>
            <button className="btab" style={{ fontSize: 13 }} aria-selected={givenSort === "dmg"} onClick={() => setGivenSort("dmg")}>Damage<span className="u" /></button>
            <button className="btab" style={{ fontSize: 13 }} aria-selected={maxedOnly} onClick={() => setMaxedOnly((v) => !v)}>Maxed<span className="u" /></button>
          </span>
        )}
      </div>

      <div className="lbhead">
        <span className="lbl">Rank</span>
        <span className="lbsearch"><span className="ico lbl" style={{ letterSpacing: 0 }}>⌕</span>
          <input value={q} onChange={(e) => onSearch(e.target.value)} placeholder="Search any account" autoComplete="off" spellCheck="false" />
        </span>
        <span className="lbl pointsh">{isRecv ? "Slashes" : "Used"}</span>
      </div>

      <div className="lbrows">
        {rows.length ? rows.map((r) => {
          const [h, n, dmg, rank] = r;
          const lb = isRecv ? r[4] : null;
          const av = avSrc(isRecv ? r[5] : r[4]);
          const me = h.toLowerCase() === (sel || "").toLowerCase();
          const maxed = !isRecv && n >= M.cap;
          return (
            <div className={"lbrow" + (me ? " me" : "")} key={h} onClick={() => pick(h)} style={{ cursor: "pointer" }}>
              <span className="rk">#{rank}</span>
              <a className="who" href={xurl(h)} target="_blank" rel="noopener" title={`Open @${h} on X`} onClick={(e) => e.stopPropagation()}>
                <Avatar handle={h} src={av} />
                <span className="nm">@{h}</span>
                {isRecv && rank === 1 && <span className="verified">👑 most slashed</span>}
                {maxed && <span className="verified" style={{ color: "var(--neg)", borderColor: "var(--neg)" }}>maxed</span>}
                {me && <span className="myrank">selected</span>}
              </a>
              <span className="pts">
                {isRecv ? fmt(n) : <>{n}<small>/{M.cap}</small></>}
                {isRecv && <small> · −{kfmt(dmg)}</small>}
                {!isRecv && <small> · −{kfmt(dmg)}</small>}
              </span>
            </div>
          );
        }) : <div className="empty">No account matches “{q}”. It may be outside the crawled set — try the card, it loads live.</div>}
      </div>
      <div className="lbcount lbl">
        {ql ? `${rows.length} match${rows.length !== 1 ? "es" : ""}`
            : isRecv ? `Top 100 of ${fmt(BOARDS.received.length)} slashed`
            : maxedOnly ? `${fmt(BOARDS.given.filter((r) => r[1] >= M.cap).length)} emptied all ${M.cap}`
            : `Top 100 of ${fmt(BOARDS.given.length)} slashers`}
      </div>
    </section>
  );
}

/* ---------------- Bot Watch board (center, tab === "bots") ---------------- */
function BotBoard({ setTab, q, onSearch, sel, botView, setBotView, onPick }) {
  const ql = q.trim().toLowerCase();
  const rows = useMemo(() => {
    const src = botView === "targets" ? BOTS.targets : BOTS.vouchers;
    const out = ql ? src.filter((r) => r.h.toLowerCase().includes(ql)).slice(0, 150) : src.slice(0, 100);
    return out;
  }, [botView, ql]);

  const isEmpty = (botView === "targets" ? BOTS.targets : BOTS.vouchers).length === 0;

  return (
    <section className="board">
      <div className="btabs">
        <button className="btab" aria-selected={false} onClick={() => setTab("recv")}>Most slashed<span className="u" /></button>
        <button className="btab" aria-selected={false} onClick={() => setTab("given")}>Slashers<span className="u" /></button>
        <button className="btab" aria-selected={true} onClick={() => {}}>Bot Watch<span className="u" /></button>
        <span style={{ marginLeft: "auto", display: "flex", gap: 14, alignItems: "center" }}>
          <button className="btab" style={{ fontSize: 13 }} aria-selected={botView === "targets"} onClick={() => setBotView("targets")}>Farmed targets<span className="u" /></button>
          <button className="btab" style={{ fontSize: 13 }} aria-selected={botView === "vouchers"} onClick={() => setBotView("vouchers")}>Bot vouchers<span className="u" /></button>
        </span>
      </div>

      <div className="lbhead">
        <span className="lbl">Rank</span>
        <span className="lbsearch"><span className="ico lbl" style={{ letterSpacing: 0 }}>⌕</span>
          <input value={q} onChange={(e) => onSearch(e.target.value)} placeholder="Search any account" autoComplete="off" spellCheck="false" />
        </span>
        <span className="lbl pointsh">Score</span>
      </div>

      <div className="lbrows">
        {isEmpty ? (
          <div className="empty">Bot Watch hasn&apos;t published yet — scores appear here after the next review pass.</div>
        ) : rows.length ? rows.map((r, i) => {
          const me = r.h.toLowerCase() === (sel || "").toLowerCase();
          return (
            <div className={"lbrow" + (me ? " me" : "")} key={r.h} onClick={() => onPick(r)} style={{ cursor: "pointer" }}>
              <span className="rk">#{i + 1}</span>
              <a className="who" href={xurl(r.h)} target="_blank" rel="noopener" title={`Open @${r.h} on X`} onClick={(e) => e.stopPropagation()}>
                <Avatar handle={r.h} />
                <span className="nm">@{r.h}</span>
                <span className={"scorechip " + tierCls(r.score)}>{r.score}<small>/100</small></span>
                {botView === "targets" && r.rank != null && <span className="verified">lb #{r.rank}</span>}
                {botView === "vouchers" && r.created && <span className="verified">{r.created.slice(0, 4)} acct</span>}
                {botView === "vouchers" && r.flagged_targets > 0 && <span className="tflag">→ {r.flagged_targets} flagged</span>}
                {me && <span className="myrank">selected</span>}
              </a>
              <span className="pts">
                {botView === "targets"
                  ? <>{fmt(r.vouches)}<small> vouches</small></>
                  : <>{r.vouches}<small> out</small></>}
              </span>
            </div>
          );
        }) : <div className="empty">No account matches “{q}”.</div>}
      </div>
      <div className="lbcount lbl">
        {ql ? `${rows.length} match${rows.length !== 1 ? "es" : ""}`
            : `Top ${rows.length} of ${fmt((botView === "targets" ? BOTS.targets : BOTS.vouchers).length)} · bar ${botView === "targets" ? BM.pub_bar_targets : BM.pub_bar_vouchers}/100`}
      </div>
    </section>
  );
}

/* ---------------- Bot Watch evidence panel (right, tab === "bots") ---------------- */
function BotDetail({ row, view, live, onJump }) {
  if (!row) {
    return (
      <aside className="feed">
        <div className="ftabs"><div className="ftab" aria-selected={true}>Evidence<span className="ar">↗</span></div></div>
        <div className="fitems"><div className="floading">Select an account on the Bot Watch board to see its evidence.</div></div>
      </aside>
    );
  }
  const d = live?.data;
  return (
    <aside className="feed">
      <div className="ftabs">
        <div className="ftab" aria-selected={true}>@{row.h}<span className="ar">↗</span></div>
        <a className="ftab" href={xurl(row.h)} target="_blank" rel="noopener">X<span className="ar">↗</span></a>
      </div>
      <div className="bdscore">
        <div className={"bdnum " + tierCls(row.score)}>{row.score}<small>/100</small></div>
        <div className="bdtier lbl">{tier(row.score)}</div>
      </div>
      <div className="bdsig">
        {Object.entries(row.sig || {}).sort((a, b) => b[1][0] - a[1][0]).map(([k, v]) => {
          const wmap = view === "vouchers" ? (BM.vweights || {}) : (BM.weights || {});
          const maxw = wmap[k] || Math.max(...Object.values(row.sig).map((s) => s[0]), 1);
          return (
            <div className="bdsigrow" key={k}>
              <div className="bdsl"><span className="lbl">{k}</span><span className="lbl">{v[0]}/{maxw} pts</span></div>
              <div className="bdbar"><i style={{ width: `${Math.min(100, (v[0] / maxw) * 100)}%` }} /></div>
              <div className="bdev lbl">{v[1]}</div>
            </div>
          );
        })}
      </div>
      {row.ev && (
        <div className="bdev2">
          {row.ev.worst_burst?.n >= 6 && <div className="fitem"><b>{row.ev.worst_burst.n}</b> distinct accounts vouched within 10 minutes · {Math.round((row.ev.worst_burst.lowqual_frac || 0) * 100)}% low-quality</div>}
          {view === "targets" && row.ev.bots_n > 0 && (
            <>
              <div className="fitem"><b>{row.ev.bots_n}</b> of {fmt(row.vouches)} vouches from suspected bot accounts ({Math.round((row.ev.bots_frac || 0) * 100)}%)</div>
              {row.ev.bots?.map((b) => (
                <div className="fitem btrow" key={b.h}>
                  <button className="fh jump" onClick={() => onJump("vouchers", b.h)}>@{b.h}</button>
                  <span className="tflag">{b.score}</span>
                  <a className="ext" href={xurl(b.h)} target="_blank" rel="noopener">↗</a>
                </div>
              ))}
            </>
          )}
          {row.ev.rings?.map((r, i) => (
            <div className="fitem" key={i}>Co-vouch ring: <b>{r.n}</b> accounts (Jaccard {r.jaccard}) — {r.sample.map((m) => <a key={m} className="fh" href={xurl(m)} target="_blank" rel="noopener">@{m} </a>)}</div>
          ))}
          {row.ev.templates?.map((t, i) => (
            <div className="fitem" key={i}>Template <b>“{t.text}”</b> used by {t.authors} authors</div>
          ))}
        </div>
      )}
      {view === "vouchers" && row.targets?.length > 0 && (
        <div className="bdev2">
          <div className="fitem"><b>Vouched for</b> — {row.flagged_targets > 0
            ? <span className="tflag">{row.flagged_targets} flagged target{row.flagged_targets !== 1 ? "s" : ""}</span>
            : <span className="lbl"> no flagged targets</span>}</div>
          {row.targets.map((t) => (
            <div className="fitem btrow" key={t.h}>
              <button className="fh jump" onClick={() => onJump("targets", t.h)}>@{t.h}</button>
              {t.tscore != null && t.tscore >= BM.pub_bar_targets
                ? <span className="tflag">flagged {Math.round(t.tscore)}</span>
                : t.rank ? <span className="verified">lb #{t.rank}</span> : null}
              <span className="lbl pts-given">+{fmt(Math.round(t.pts || 0))}</span>
              <a className="ext" href={xurl(t.h)} target="_blank" rel="noopener">↗</a>
            </div>
          ))}
        </div>
      )}
      {row.tweets?.length > 0 && (
        <div className="bdtweets">
          <div className="lbl" style={{ marginBottom: 6 }}>sample vouches</div>
          {row.tweets.map((u, i) => <a key={i} href={u} target="_blank" rel="noopener">tweet ↗</a>)}
        </div>
      )}
      <BotCardBtn row={row} live={d} />
      <div className="bddisc lbl">Anomaly indicators from public ledger data — not proof of automation.</div>
    </aside>
  );
}

function BotCardBtn({ row, live }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="pacts" style={{ marginTop: 12 }}>
      <button className="pact" disabled={busy} onClick={() => downloadBotCard(row, live, "png", setBusy)}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 21h16"/></svg>
        {busy ? "Rendering…" : "Evidence card"}
      </button>
    </div>
  );
}

/* ---------------- Activity feed (right) ---------------- */
function FeedPanel({ sel, live }) {
  const [scope, setScope] = useState("me"); // me | all
  const [showV, setShowV] = useState(true);
  const [showS, setShowS] = useState(true);
  const [global, setGlobal] = useState(null);

  useEffect(() => {
    let alive = true;
    const load = () => fetch("/api/feed").then((r) => r.json()).then((d) => alive && setGlobal(d.entries || [])).catch(() => {});
    load(); const id = setInterval(load, 30000); return () => { alive = false; clearInterval(id); };
  }, []);

  const meFeed = live?.data?.feed || null;
  const entries = scope === "all" ? global : meFeed;
  const filtered = (entries || []).filter((e) => (e.kind === "vouch" ? showV : showS));

  return (
    <aside className="feed">
      <div className="ftabs">
        <button className="ftab" aria-selected={scope === "all"} onClick={() => setScope("all")}>All<span className="ar">↗</span></button>
        <button className="ftab" aria-selected={scope === "me"} onClick={() => setScope("me")}>{sel ? "@" + sel : "Account"}<span className="ar">↗</span></button>
      </div>
      <div className="ftog">
        <div className={"tog" + (showV ? " on" : "")} onClick={() => setShowV((v) => !v)} role="switch" aria-checked={showV}><span className="sw"><i /></span>Vouches</div>
        <div className={"tog s" + (showS ? " on" : "")} onClick={() => setShowS((v) => !v)} role="switch" aria-checked={showS}><span className="sw"><i /></span>Slashes</div>
      </div>
      <div className="fitems">
        {entries == null ? <div className="floading">Loading activity…</div>
          : filtered.length === 0 ? <div className="floading">{scope === "me" ? "No matching activity for this account." : "No recent activity."}</div>
          : filtered.slice(0, 40).map((e, i) => (
            <div className="fitem" key={i}>
              <Avatar handle={e.handle} src={e.avatar} size="feed" />
              <div>
                <div className="fhead">
                  <span><a className="fh" href={xurl(e.handle)} target="_blank" rel="noopener">@{e.handle}</a> <span className="ft">· {ago(e.ts)}</span></span>
                  <span className={"fpts " + (e.points >= 0 ? "pos" : "neg")}>{e.points >= 0 ? "+" : "−"}{fmt(Math.abs(e.points))}</span>
                </div>
                <div className="fbody">
                  <span>{(e.text || "").slice(0, 90)}</span>
                  {e.url && <a href={e.url} target="_blank" rel="noopener">↗</a>}
                </div>
              </div>
            </div>
          ))}
      </div>
    </aside>
  );
}
