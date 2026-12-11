# Persona: Nodes (0DTE dealer-gamma trader)

## 1. Why the current page fails me
1. **Price-only journal posing as a GEX tool.** Signals are PDH/PDL, THIRD_TAP, MIDPOINT. No king node, gatekeeper, flip or wall; `has_gex` is mostly false, so regime reads UNKNOWN. I can't see what dealers are forced to do.
2. **Its own stats say the grades are noise.** Grade A: 0/14 wins. B: 0/5. AVOID fires on 115 of 145 setups, so it carries no information. A confident badge that loses teaches false confidence.
3. **Concepts are a glossary, not a lesson.** Cards sit apart from the tape. Nothing says "this node flipped, so dealers must now sell into strength."

## 2. Rebuild: the Node Tape
**One screen.** Candles on the left 70%, strike ladder on the right 30%, shared y-axis (as in the vault). Ladder bars: green call GEX, red put GEX; toggle Net / Node Δ / Call-Put. King node (max |GEX|) is thick and gold; gatekeeper (nearest node between spot and king) is outlined. Flip, callWall and putWall are labeled lines across the candles. Scrubber below with event pins; space, arrows, 1x/4x/16x.

**Feel:** a film where walls breathe and price reacts. The ladder animates with the scrub head.

**Node change visualization:** growing nodes widen, shrinking ones fade, and the crown slides to a new king with a ribbon from old strike to new. A ghost of the old king lingers 10 minutes. Rolling walls leave a staircase line.

**Call-outs that matter (~6/day):** king change; gatekeeper absorbed or broken; flip cross; wall roll or break; node sign flip (support to resistance); air pocket opening (3+ thin strikes ahead of spot). Each says "dealers must ___" with that minute's numbers.

**Noise, delete:** THIRD_TAP, MIDPOINT, OR_BREAK, bare PDH/PDL, A/B/C grades.

**Learning path:** Level 1 king/pin, Level 2 flip/floor/ceiling, Level 3 air pocket/rolling walls. A lesson unlocks when a real example appears in the replay you're watching.


## 3. Signature moments
1. **Crown Slide.** The king moves 692 to 695; the crown glides, the replay drops to 0.25x, and a card says "Magnet moved +3; dealers now hedge toward 695." Optional Predict-first (up/down/pinned) with a running score.
2. **Flip Cross.** On crossing gammaFlip the background shifts from calm blue (positive gamma, mean-reverting) to hot red (negative gamma, accelerating). A live ticker compares the next 30 minutes' range with the prior 30.
3. **Gauge with receipts.** A persistent AVOID / HIGH CONFIDENCE gauge. Click it to see each rule lit or dark for that minute. The end-of-day scorecard shows minutes in each state and the realized 30-minute range after each.

## 4. AVOID vs HIGH CONFIDENCE
Rules use `spot, callWall, putWall, flip, top5[strike,gex]` and 3m candles.

**AVOID**
- Flip chop: |spot-flip| < 0.15% and 2+ flip crosses in 30 min.
- Node soup: top-2 |GEX| within 20%, so no king.
- Unstable map: king strike changed 2+ times in 30 min.
- Wedged: callWall-putWall under 1.0 pt.
- GEX missing: automatic AVOID with a "levels only" watermark.
- Final 15 min, king over 1% away.

**HIGH CONFIDENCE**
- Pin fade: spot > flip (positive gamma), king within 0.3%, king |GEX| >= 1.5x second node. Fade extremes toward the king.
- Gatekeeper break into air pocket: 3m close beyond the gatekeeper, next node |GEX| < 40% of it, spot < flip (negative gamma). Target the next node.
- Wall reject: callWall or putWall tag in positive gamma, then a close back inside.

**Honesty rule:** with only a handful of GEX days these are hypotheses. Show n and hit rate beside every rule, and label "unproven" when n < 20.
