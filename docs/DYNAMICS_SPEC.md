# King-node dynamics spec

Goal: show how the king node behaves in uptrends and downtrends. Does it act as a magnet? When a node breaks, how fast does price reach the next one? Where are the gatekeepers and the air pockets? Every number comes from `days[d].gex` (per-minute snapshots, top 5 strikes) plus 3m `bars`. No lookahead: any label drawn at time t uses only data at or before t. Outcome fields (speeds, reached) are filled after the fact and shown only once the replay cursor passes them.

## Definitions (per snapshot)
- **King**: the strike with max |gex| in the snapshot.
- **Gatekeeper**: a node strictly between spot and king with |gex| ≥ 0.35·|king|. If more than one qualifies, take the one nearest spot.
- **Air pocket**: a gap between 2 adjacent listed strikes (including spot as a boundary) that is ≥ 3.0 pts wide with no listed node inside. Store `[lo, hi]`.
- **Distance to king**: `dk = king − spot`, signed.

## Engine output: `days[d].dyn`
```
dyn = {
  series: [[t, spot, king, king_gex, dk, gate_strike|null, [[lo,hi],...air]], ...],  // 1 per snapshot (thin to every 2nd if >400)
  king_moves: [{t, from, to, dir:"UP"|"DOWN", spot, trend_30m:"UP"|"DOWN"|"FLAT", leads_price: bool|null}],
  magnet: {n_windows, conv_rate, median_dk_start, median_dk_end},
  breaks: [{t, strike, dir:"UP"|"DOWN", sign:"POS"|"NEG", next_strike|null, mins_to_next|null, pts_per_min|null, through_air: bool, reached: bool}],
  pocket_runs: [{t, lo, hi, dir, mins, pts_per_min}],
  gate_tests: [{t, strike, result:"HOLD"|"BREAK", mins}]
}
```
- **king_moves**: one entry per king change. `trend_30m` is the sign of spot change over the prior 30 min (FLAT if under 0.15%). `leads_price` is true if within the next 30 min spot moved ≥ 50% of the way toward the new king, false if not, and null if fewer than 30 min of data remain.
- **magnet**: 30-min windows that start with |dk| ≥ 1.5. Converged means |dk| shrank by ≥ 50% by the window end. `conv_rate` = converged / n_windows.
- **breaks**: a 3m bar close crosses a node strike (from the snapshot at that time) by ≥ 0.25. `next_strike` is the next listed node beyond it in the break direction. `mins_to_next` is how long until a bar high or low touches it (cap at 90 min; `reached` = touched within the cap). `through_air` is true if the gap to next_strike is an air pocket. `pts_per_min = |next − strike| / mins`.
- **pocket_runs**: price enters an air pocket and exits the far side. Record the speed.
- **gate_tests**: price comes within 0.3 of a gatekeeper. HOLD means it reverses ≥ 1.0 before closing beyond it; BREAK means it closes beyond by ≥ 0.25.

## Engine output: `stats.dynamics` (across all GEX days)
- `king_vs_trend`: counts of king move dir × trend_30m, plus leads_price %.
- `magnet`: pooled conv_rate, split by regime (POS/NEG gamma by king sign).
- `break_speed`: median pts_per_min `through_air` vs not, and `reached` %.
- `gate`: HOLD % vs BREAK %.

Each gets `n` and `days`. Mark `unproven` if n < 30.

New callout kinds (tier 1): `GATEKEEPER_HOLD`, `GATEKEEPER_BREAK`, `POCKET_RUN`, `KING_LEADS`. Each has plain-English text, e.g. "Broke 710 into air pocket 705–710 — reached 705 in 6 min (0.8 pts/min)".

## Frontend
- **Hover**: show a tooltip on a bubble with strike, gex in $M, role (KING/GATEKEEPER/node), POS/NEG, and Δ vs 15 min ago. **Click** a bubble to pin it (stop replay) and highlight that strike's row across time.
- **Overlays** (toggle key `G`, on by default):
  - Shade the current air pockets as faint amber bands from cursor−10 bars to the cursor.
  - Gatekeeper gets a dashed white ring plus a "GATE" tag.
  - Thin dotted line from spot to king, labeled `dk`.
  - Break arrows: when a break happens, draw an arrow from the strike to next_strike. Once reached (only when the cursor has passed), label it "6m · 0.8/min".
- **"King Dynamics" panel** (under the ladder, or as a tab in the rail):
  - Sparkline of dk over time up to the cursor (0 line = at king).
  - Pills for the latest king move, trend, and leads?
  - Today's break and gate list with speeds.
  - Across-days summary from `stats.dynamics`, with an unproven tag.
- **Debrief view**: add a "Dynamics" section rendering `stats.dynamics` as tables.
