# Studio persona: SPY Replay rebuild brief

## 1. Top 3 design failures (blunt)
1. **No hero, no story.** Three equal columns (calendar/notes, chart, ladder) fight for attention. The chart is the only thing that matters and it gets a middle slot with cards floating over it. The reference leads with a day banner: date, regime badge, one-line headline ("GEX Flip Reclaim & 7100 Wall Magnet"). We open on a form.
2. **Chrome beats content.** Calendar, grade buttons, tags, a textarea, two checkboxes and a score all sit on the main screen. The journal belongs to the end of the day, not the whole time. The reference parks dates in a grouped Vault.
3. **Node changes aren't events.** Call-outs pop as cards over price and hide candles. The reference uses timeline pins plus one pinned callout. Our confidence ring is a gauge with no verdict: AVOID vs HIGH CONFIDENCE should be the loudest word on screen.

## 2. The rebuild

**Views (4):** Vault (pick a day) > **Replay** (hero) > Debrief (journal and grade) > Path (learning, opened from chapters). The vault groups days by regime ("Flip Reclaim", "Pin Day", "Negative Gamma Trend") and by date, with a verdict dot per day.

**Replay wireframe**
```
+----------------------------------------------------------------------+
| DEC 11 2026  [FLIP RECLAIM]  Sweep at 7027 fuels 7090 reclaim   AVOID |
|                                            (verdict chip, right) HC  |
+--------+--------------------------------------------+----------------+
| VAULT  |  HUD: 10:42  SPY 709.4  net GEX +1.2B      | STRIKE LADDER  |
| (slim, |                                            |  7100 CALL WALL|
| col-   |   candles + node lines + flip trail        |  7090 FLIP  <  |
| lapsed |        ^pin  ^pin     ^pin                 |  7060 PUT WALL |
| to     |   [callout pinned at active pin only]      |  bars grow as  |
| icons) |   ghost path (future, 8% opacity)          |  you scrub     |
+--------+--------------------------------------------+----------------+
| [|<] [>] 1x 2x 4x   ----o----|--P--|----P--------  10:42 / 16:00     |
| CHAPTERS: Open sweep | Flip reclaim | Wall pin | Close   (4 cards)   |
+----------------------------------------------------------------------+
```
Chart takes ~62% of width and ~70% of height. The ladder is quiet until a node changes. Notes are one drawer, opened with `N`.

**Type scale (px):** 11 mono label, caps, +0.08em tracking / 13 body / 15 callout / 22 chapter title / 40 verdict word. Fonts: Space Grotesk (display), Inter (body), JetBrains Mono (all numbers, tabular).

**Tokens**
- `--bg #05070a`, `--panel #0b0f14`, `--line #1a222c`, `--text #e6edf3`, `--mute #6b7785`
- `--pos #00f0ff`, `--neg #d946ef`, `--flip #f59e0b`, `--pol #f43f5e`
- `--avoid #f43f5e`, `--hc #22d3ee`. Candles keep cyan up and purple down.
- One accent per meaning, and none are reused. Amber only ever means flip.

**Motion:** 180ms ease-out for state changes and 600ms for chapter transitions, with `prefers-reduced-motion` honored.  Only the playhead loops.

**Call-outs without clutter:** one active callout at a time, anchored to its pin and docked beside the candle, never over it. Past pins shrink to 6px dots. The chart dims to 85% for 400ms while a node-change callout reads (default: no hard pause). Chapter cards live in the bottom strip, and the active one expands.

## 3. Signature moments
1. **The node migration:** at a GEX change the ladder bar for the old wall slides to its new strike while a thin trail line draws across the chart behind price. You see the wall move.
2. **Verdict stamp:** when the replay crosses a regime shift, the header chip flips from AVOID to HIGH CONFIDENCE with a single amber flash and a one-line "why".
3. **Lesson through-line:** a chapter card carries a "Learn this" chip. Tapping it dims the chart, spotlights the exact strike and candles on screen, and plays a 20-second micro-lesson over the real replay. Pass a one-tap predict check and the concept is marked learned.

## 4. Borrow vs improve
**Borrow:** palette, regime-grouped vault, day banner, overlay toggles, ladder modes, live HUD, event pins.
**Improve:** The reference is dense (tiny type, all overlays on). We default to fewer overlays, loud verdicts, a learning path, and a post-day Debrief.
