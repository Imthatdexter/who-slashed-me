import BOTS from "../../lib/bots.json";

export const metadata = {
  title: "Bot Watch — how scoring works",
  description: "The exact signals, weights, and baselines behind the Bot Watch vouch-anomaly scores.",
};

const BM = BOTS.meta;
const SIGNALS = [
  ["burst", "Coordinated burst", "The largest number of distinct accounts to vouch within any 10-minute window (no account can vouch a target twice), weighted by the share of window participants that are minimum-tier or game-era accounts. Organic viral vouching has varied author quality; farmed bursts are uniformly low-quality. Verified against a time-shuffled null: real bursts score ~5× above chance."],
  ["recency", "Voucher recency", "Share of vouchers whose X accounts were created on/after the game era. A high share means the account's support was manufactured during the campaign."],
  ["clustering", "Creation-date clustering", "The largest number of an account's vouchers created within any 7-day window, expressed as lift over the expected density. Mass-created account batches produce 10–50× lifts."],
  ["rings", "Co-vouch rings", "Groups of 5+ accounts whose vouch targets overlap (mean Jaccard ≥ 0.6). Rings of mature accounts are discounted — they may be real communities; rings of game-era accounts count fully."],
  ["tiers", "Points-tier anomaly", "Vouch points encode the voucher's quality tier. This measures over-representation of minimum-tier vouches and the divergence of the account's tier histogram from the population."],
  ["templates", "Template duplication", "Distinctive vouch-tweet templates (mentions, digits, and URLs masked) shared by 3+ different authors on the same account. The plain form “vouch @x” is excluded — it's the game's intended usage."],
  ["cosmetic", "Cosmetic swarm", "Default avatars and digit-heavy handles among an account's vouchers, compared against base rates across all 87k+ participants. A corroborator only — never sufficient alone."],
];
const VSIGNALS = [
  ["age", "Account age", "Days between the X account's creation (decoded from its snowflake ID) and its first vouch. Full weight for accounts created in the game era; half for <30 days at first vouch."],
  ["ring", "Ring membership", "Size and cohesion of the co-vouch ring the account belongs to."],
  ["template", "Shared template", "The account vouches using a text template that 3+ other accounts also use."],
  ["avatar", "Default avatar", "The X profile image is the platform default."],
  ["session", "Single-session vouching", "All of the account's vouches happen on one calendar day, or inside a qualifying coordinated burst."],
  ["handle", "Handle pattern", "Digit-heavy handle, compared against the population base rate."],
];

function Row([k, name, desc], w) {
  return (
    <tr key={k}>
      <td className="k">{name}</td>
      <td className="w">{w ? `${w} pts` : "—"}</td>
      <td>{desc}</td>
    </tr>
  );
}

export default function Method() {
  const b = BM.baselines || {};
  return (
    <div className="method">
      <header>
        <a href="/">← Slash Registry</a>
        <h1>Bot Watch — the method</h1>
        <p className="lead">
          Bot Watch scores <b>vouching anomalies</b> from the public Commons ledger. It exists because the
          top-1000 reward incentivizes manufactured vouches. A score is <b>not an accusation of any individual</b> —
          it is a set of statistical indicators that a human should examine. Every published account carries its
          evidence and sample tweets; judge for yourself.
        </p>
      </header>

      <section>
        <h2>What a score is</h2>
        <p>
          Each farmed-target account gets 0–100 from seven weighted signals; each voucher account gets 0–100 from
          six. Percentile baselines are computed from the crawled population itself (top 2,500 accounts of the
          reward zone, {BM.counts?.vouches?.toLocaleString?.() ?? 0} vouches, {BM.counts?.authors?.toLocaleString?.() ?? 0} voucher
          accounts), so thresholds track the data rather than magic numbers. Weights:
        </p>
        <table>
          <thead><tr><th>Signal (targets)</th><th>Weight</th><th>What it measures</th></tr></thead>
          <tbody>{SIGNALS.map((s) => Row(s, BM.weights?.[s[0]]))}</tbody>
        </table>
        <table>
          <thead><tr><th>Signal (vouchers)</th><th>Weight</th><th>What it measures</th></tr></thead>
          <tbody>{VSIGNALS.map((s) => Row(s, BM.vweights?.[s[0]]))}</tbody>
        </table>
      </section>

      <section>
        <h2>Publication bars — under-claiming on purpose</h2>
        <p>
          An account appears on the public board only if it clears all of:
        </p>
        <ul>
          <li><b>Farmed targets:</b> ≥ {BM.min_vouches} vouches, score ≥ {BM.pub_bar_targets}, and at least two
            independent signals each contributing ≥ 8 points.</li>
          <li><b>Vouchers:</b> score ≥ {BM.pub_bar_vouchers}, ≥ 3 vouches, and at least one hard evidence bit
            (game-era creation, default avatar, or a shared template).</li>
        </ul>
        <p>
          Everything below the bars is simply not published. We would rather miss a farm than mislabel a real
          community.
        </p>
      </section>

      <section>
        <h2>Known gray zones — and how they&apos;re handled</h2>
        <ul>
          <li><b>Vouch-for-vouch communities are legitimate.</b> Reciprocity never adds score and can subtract up
            to 5 points; rings of mature accounts earn at most 40% of nominal ring points.</li>
          <li><b>Going viral is legitimate.</b> The burst signal multiplies by the low-quality share of each
            window precisely so that a big organic spike (varied, established accounts) doesn&apos;t score.</li>
          <li><b>Plain “vouch @x” tweets are the game working as intended</b> and carry no template signal, no
            matter how many people use them.</li>
          <li><b>Cosmetic signals alone never publish.</b> A default avatar proves nothing by itself.</li>
        </ul>
      </section>

      <section>
        <h2>Current calibration</h2>
        <p>
          Baselines ship inside the data file, so this page can never drift from the scoring code:
        </p>
        <pre>{JSON.stringify({ weights: BM.weights, vouch_weights: BM.vweights,
          publication_bars: { targets: BM.pub_bar_targets, vouchers: BM.pub_bar_vouchers },
          baselines: b, counts: BM.counts }, null, 1)}</pre>
        <p className="small">
          Detection code: <code>scripts/detect_bots.py</code> · crawl: <code>scripts/sweep_vouches.py</code> — both in
          the public repository. Methodology version {BM.methodology_version}.
          {BM.generated_at ? ` Generated ${BM.generated_at.slice(0, 10)}.` : ""}
        </p>
      </section>

      <section>
        <h2>Appeals</h2>
        <p>
          If you believe an account is mis-scored, open an issue on the repository with the handle and context.
          Scores are recomputed from the ledger on every publish; a methodology fix lands on the next build.
          {BM.disclaimer ? ` — ${BM.disclaimer}` : ""}
        </p>
      </section>
    </div>
  );
}
