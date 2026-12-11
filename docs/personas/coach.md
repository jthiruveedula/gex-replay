# Coach: Learning Path Redesign

## 1. Why the current path is flat (blunt)
- It is a glossary with checkboxes. Nobody finishes a list.
- Concepts live in a separate tab from the chart. The learner reads "gamma flip", then has to go hunting. Learning happens at the chart, not in a card.
- "Seen in data" jump buttons are links, not experiences. You teleport, but nothing asks you to think.

## 2. Redesign: "The Dealer's Day" (missions + skill tree)
**Story:** You shadow the dealer on the other side of every trade; each concept is a dealer hedging rule. Five Acts follow the levels (Regime, Map, Traffic, Trend, Trade); an Act unlocks when you pass its mission.

**Skill tree:** nodes are concepts, edges are prerequisites (GEX sign -> flip -> walls -> king -> gatekeeper...). Mastery is earned by predictions (3 correct calls on real days), not checkboxes. 

**Each concept = card with three parts:** one-line metaphor, one-sentence rule, one tiny looping visual (a ball on a surface drawn from live data: bowl for +GEX, ridge for -GEX, etc.).

**Plug into replay (exact mechanics):**
1. **Lens toggle:** a "Learn lens" on the replay chart. When on, the active concept is drawn on the chart in its metaphor style (flip = tilting line, wall = ceiling/floor bars, air pocket = hatched gap).
2. **Light-up:** the engine already emits node events; when one matches a concept, a toast appears ("FLIP just crossed: Level 2 lesson") and the concept's skill node pulses.
3. **Pause-and-predict:** at tagged events the replay auto-pauses 3 seconds before resolution: "Spot is 4 pts under the king. Pin, reject, or break?" Learner clicks, replay resumes, result and score show. Wrong answers show the rule that applied.

## 3. Three signature moments
- **The Rug Pull:** replay slows when price loses the flip; the background tints red, a trapdoor animation opens, chips: "Dealers now SELL dips." Quiz: "Where is the next floor?"
- **The Magnet:** after 14:30 the king node pulls; a thread draws from spot to the king while the learner guesses the close. Reveal shows the actual close vs the king.
- **The Gatekeeper Fight:** spot hits the node between it and the king; a health bar shows tap count (1st strong, 3rd spent). Predict: holds or breaks.

## 4. Five core concepts rewritten
**GEX sign**
- Metaphor: a bowl (+) or a hilltop (-): the ball either rolls back or rolls away.
- Rule: +GEX means fade extremes; -GEX means follow momentum, and size down.
- Watch: the regime badge; in + the candles chop back, in - they run.

**Flip**
- Metaphor: a trapdoor in the floor of the market.
- Rule: below flip, dealers flip from cushioning to pushing; do not buy the first bounce.
- Watch: the dashed flip line.

**Walls**
- Metaphor: ceiling and floor of a room, biggest beam above and below.
- Rule: first touch is a fade; the third touch is likely to break.
- Watch: the tap counter on each wall.

**King node**
- Metaphor: a magnet; the bigger the node, the stronger the pull into the close.
- Rule: trade toward and around the king, never through it.
- Watch: distance spot-to-king shrinking into 15:30; price pinning near it.

**Air pocket**
- Metaphor: an empty stretch of highway between two toll booths.
- Rule: price moves fast through the gap; it is a route, never a target, so do not enter inside it.
- Watch: speed (bars per point) when spot crosses the hatched zone, then a stall at the next node.

Also: every AVOID/HIGH CONFIDENCE call-out carries a concept chip that opens its card; the Day Report recaps predictions and traps avoided.
