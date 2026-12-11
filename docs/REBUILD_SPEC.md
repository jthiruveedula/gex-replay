# Journal rebuild spec (synthesis of docs/personas/*.md)

User verdict on v1: disliked. Main complaint: **GEX bubbles missing** — they want to watch the
replay *with* the GEX node bubbles (like a pro terminal) and see call-outs on top so they can
correlate price with node changes. Everything below serves that.

## Product shape — 3 views, one hero
1. **Replay (hero, default)** — the chart IS the product.
2. **Path** — learning path (coach.md): Acts/skill tree, metaphor + rule + "what to watch", each concept
   links to real moments; concept chips on replay events open the card.
3. **Debrief** — honest stats (risk.md): per setup kind n, win%, mean R, day-bootstrap CI, verdict;
   per-day recap + notes (localStorage).

Days are picked from a **Vault strip** at the top of Replay (not a left column): Dec 1–11 chips grouped
by day type, badge `GEX` when the day has snapshots, dim "price only" otherwise.

## Replay screen (studio.md wireframe, tape.md controls)
```
┌ Vault strip: [Dec1][Dec2]…[Dec10 GEX][Dec11 GEX]      verdict chip  AVOID / CAUTION / GO ┐
├──────────────────────────────────────────────────────────────┬──────────────┤
│ candles (dark theme) + GEX BUBBLES at strikes over time   │ strike ladder│
│ call wall line (cyan dash) / put wall (magenta dash)          │ top-5 bars   │
│ king node crown + fading trail when king moves                │ king ♛ row   │
│ PDH/PDL/OR lines; setup boxes (entry/stop/target)             │ Δ vs 15m ago │
│ one status line (bottom-left of chart) replaces, never stacks │              │
├──────────────────────────────────────────────────────────────┴──────────────┤
│ scrubber with event pins (colored by kind) · ▶ 1x 2x 4x 8x 16x · time       │
│ chapter strip (thin)                                                         │
└──────────────────────────────────────────────────────────────────────────────┘
```
- **GEX bubbles (must-have)**: for each 3m bar time t, take the latest snapshot ≤ t; draw a circle at
  (t, strike) for each of the 5 levels; radius ∝ sqrt(|gex|) (normalize per day, clamp 2–14px);
  color pos `#00f0ff` / neg `#d946ef`, alpha ~0.55; king (max |gex|) gets ring + brighter. Only up to
  the replay cursor (no lookahead). Draw on a canvas overlay synced via
  `timeScale().timeToCoordinate` and `series.priceToCoordinate`; redraw on visible-range change/resize.
  Toggle button "Bubbles". Days without GEX: banner "No GEX captured for this day — price-only".
- **Walls**: call wall / put wall step lines from snapshots (ignore `flip` when it is ≤ 100 — the source
  sends placeholder 50).
- **Ladder rail**: the 5 levels at cursor time sorted by strike, bar length ∝ |gex|, sign color,
  spot marker, Δ arrow vs snapshot ~15 min earlier, king crown. Animate row changes (200ms).
- **Call-outs**: three tiers (tape.md). Tier 1 node events (KING_CHANGE, NODE_SIGN_FLIP, wall rolls,
  AIR_POCKET) → pin on scrubber + marker on chart + status line + short pulse on the ladder row.
  Tier 2 price events (PDH/PDL, OR, taps) → small chart marker only. Detail card only on pause or
  click (one card, replaces). Each carries a concept chip linking to Path.
- **Setups**: default show only grade A and AVOID; draw entry/stop/target box that resolves to
  +R / −R when the cursor passes the exit; toggle "All setups".
- **Verdict chip** (risk.md traffic light) recomputed at cursor: RED/AVOID, AMBER/CAUTION,
  GREEN/GO, with the reasons list on hover; label "unproven (n<30)" when the backing bucket is thin.
- **Keys**: Space play/pause · `[` `]` speed · ←/→ step bar · N/P next/prev tier-1 event ·
  X next AVOID · R loop ±10 bars around cursor at 1x · B bubbles · L ladder.
- **Predict mode** (coach.md, optional toggle): auto-pause 1 bar before a tier-1 event, ask
  "Up / Down / Chop next 30m?", reveal, keep score in localStorage.

## Visual language
Black `#050608` bg, no grid, panels `#0b0d12`, hairlines `#1c2030`; text `#e6e8ee` / muted `#8a90a2`;
pos `#00f0ff`, neg `#d946ef`, flip/king `#f59e0b`, alert `#f43f5e`. Mono numerals
(JetBrains Mono / ui-monospace), UI font Inter/system. Candles: keep v1 dark theme
(up `#22d3ee`, down `#a855f7`). Motion subtle and purposeful; respect prefers-reduced-motion.

## Engine changes (risk.md) — additive to journal.json schema
- Stop = max(1.0 × ATR14 on 3m bars, structure) instead of ~1pt; target 2R; outcome in R (`r`),
  keep `mfe_r`, `mae_r`.
- `stats.by_kind[k]`: n, days, win, mean_r, median_r, ci_lo, ci_hi (bootstrap by day, 1000 resamples,
  fixed seed), verdict GREEN (ci_lo>0 and n≥30) / AMBER / RED (ci_hi<0) and `unproven` = n<30.
- Fix: outcome scan must start at the bar AFTER entry.
- `gex` snapshots: drop flip ≤ 100 (set null).
- Callouts get `tier` 1|2.
