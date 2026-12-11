# Persona: Tape (fast SPY scalper, reviews at 8x)

## 1. Top 3 reasons the current page wouldn't help me

1. **Text pop-ups fight the tape.** 15-25 callouts a day stack as cards top-right of the chart. At 8x, a 3m bar passes every ~0.3s, so cards stack, overlap, and cover the price action I came to watch. I can't read a two-sentence lesson ("A held retest of a broken level is a classic follow entry...") while candles fly. I'd mute them in 10 seconds.
2. **No jump-to-moment, and no replay of a moment.** A tick strip and a chapter strip tell me where things are but not which ones matter. I can't hit "next A-grade setup" or "next AVOID" or "next flip cross". I also can't loop the 10 bars around a trade at 1x after watching it at 8x. That is the whole job: find the bar, rewatch the bar.
3. **Setups are a checklist, not a trade on the chart.** 30 setups a day, each a 7-factor list in a side panel. I can't see entry/stop/target as lines on the candles, so I can't tell whether price tapped stop first or hit target. Calendar and notes on the left use a third of the screen. Chart, my actual subject, is cramped.

## 2. Rebuild concept

**Layout.** Chart takes ~75% of the width. Thin right rail (GEX ladder, ring collapsed into one "bias" chip). Date picker becomes a top-bar dropdown with day-type badges (RANGE/TREND/WHIPSAW). No left column.

**Controls.** Space = play/pause. 1x/2x/4x/8x/16x on `[ ]`. Arrow keys step one bar. `N`/`P` = next/prev call-out. `G` = next A/B setup, `X` = next AVOID. Click anywhere on the scrub bar to seek. Scrub bar is a mini price line with pins colored by severity (go/avoid/warn). Only A-grade and AVOID pins render by default; the rest are filter toggles. `R` replays the last moment (see below). Playback auto-drops to 1x when a pin fires, so you never miss it (toggle).

**Call-outs without clutter.** Three tiers:
- Tier 1: a marker on the bar plus a 3-5 word label ("Flip lost", "PDH retest"). Always visible, no card.
- Tier 2: a single status strip under the chart shows the *current* call-out as one line. It replaces itself; never stacks.
- Tier 3: lesson text appears only on click or hover, or when paused. Replay never opens a modal. Concept lessons live in a "Learn" drawer keyed to the current call-out ("Why this matters").

AVOID/GO is a persistent traffic-light chip next to the price (red/amber/green) driven by the live factor score, so I read the stance in a glance instead of a paragraph.

**Trade idea drawn and resolved.** When a setup fires, draw three horizontal lines from the entry bar forward: entry (white), stop (red), target (green), with a shaded risk/reward box. The grade is a letter badge on the box. The box extends live as bars print. On touch, it resolves: the box flashes green/red, shows "+R" or "-R", MFE/MAE ticks, and freezes into a faded ghost on the chart. A "scorecard" counter (A: 3W/1L, AVOID: 0W/4L) updates in the corner. Factor checklist is a hover tooltip on the badge, not a panel.

## 3. Signature moments

1. **"Show me the bar."** Press `X` on an AVOID: replay jumps to 5 bars before, plays at 1x, draws the setup box, and then shows what happened. The box resolves red. Counter: "AVOID setups lost 4 of 5 today."
2. **Moment loop.** Hit `R`. It loops the last ±10 bars around the pin at 1x with the stop/target lines visible, as many times as I like. Drag the loop edges to widen. Hit `Esc` to resume 8x.
3. **Ghost-the-other-side.** After resolution, a ghost "what if I'd faded it" box appears on one key. It lets me see the opposite trade in the same bars, which is how I learn when a node held versus failed.

## 4. Cut entirely

- Stacked pop-up cards on the chart.
- The left column (calendar grid, day summary, journal notes). Replace with the dropdown and a one-line headline.
- Chapter strip with long paragraphs. Keep phase labels only (Open/Mid/Close) as scrub-bar segments.
- Confidence ring (replace with the chip).
- Showing all 30 setups. Default to A and AVOID only.
- Auto-generated prose lessons inline during playback.
