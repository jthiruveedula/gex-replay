# GEX Replay Journal — shared spec

Goal: pick a calendar date, watch that day's SPY replay like a video. Callouts pop on node changes
(flip, walls, node sign flips, king node changes, PDH/PDL reactions). Each callout links to a simple
concept lesson. Setups get an A/B/C/AVOID grade with a factor checklist, then the real outcome is shown,
so the user learns when to avoid and when to go with high confidence. Do not change site/index.html.

## Data sources (read-only)
- `data/gex.sqlite`: candles_1m, candles_3m(t ms, day, o,h,l,c,v, rth), day_levels(day, prev_day, pdh, pdl, pdc),
  gex_snapshots(day, ts ms, spot, call_wall, put_wall, flip), gex_levels(day, ts, rank, strike, gex) top-5 per snapshot,
  heatmap_changes(day, ts, kind, strike, old, new, spot), pdh_pdl_reactions(day, t, level, price, reaction).
- GEX currently EMPTY on disk (user approval pending). Every feature must degrade gracefully to price-only.
- Days shown: >= 2026-12-01. Times: epoch seconds; site shifts to ET wall clock (see tz() in site/index.html).

## Output: `site/journal.json` (written by scripts/journal_engine.py)
```
{
 "symbol":"SPY","generated":"ISO",
 "concepts":[{"id":"flip","level":1,"title":"Gamma Flip","simple":"1-2 plain sentences","rule":"what to do",
              "avoid":"when not to trade","color":"#f59e0b"}],
 "days":{"2026-12-10":{
   "bars":[[sec,o,h,l,c,v]],                         // 3m bars incl. ext hours
   "levels":{"pdh":0,"pdl":0,"pdc":0},
   "gex":[[sec,spot,callWall,putWall,flip,[[strike,gex],...]]],   // [] if none
   "summary":{"open":0,"close":0,"chg_pct":0,"hi":0,"lo":0,
              "regime":"POS_GAMMA|NEG_GAMMA|MIXED|UNKNOWN",
              "day_type":"RANGE|TREND_UP|TREND_DOWN|WHIPSAW",
              "title":"auto headline","playbook":"which concept played out","has_gex":false},
   "callouts":[{"t":sec,"kind":"FLIP_CROSS_UP","concept":"flip","severity":"go|avoid|warn|info",
                "title":"short","text":"1-2 sentences w/ numbers","price":0,"strike":null}],
   "chapters":[{"t0":sec,"t1":sec,"phase":"Open|Morning|Midday|Afternoon|Close","title":"","text":""}],
   "setups":[{"t":sec,"side":"LONG|SHORT","grade":"A|B|C|AVOID","score":0,
              "factors":[{"name":"","ok":true,"note":""}],
              "entry":0,"stop":0,"target":0,
              "outcome":{"fwd15":0,"fwd30":0,"mfe":0,"mae":0,"result":"WIN|LOSS|FLAT"}}]
 }},
 "stats":{"by_kind":[{"kind":"","n":0,"hit":0.0,"avg_fwd30":0.0}],
          "by_grade":[{"grade":"A","n":0,"win":0.0,"avg_pts":0.0}],
          "keep":["plain-language rules backed by data"],"avoid":["..."]}
}
```

### Callout kinds -> concept id
GEX (only when gex present): FLIP_CROSS_UP/DOWN (flip), FLIP_MIGRATE (flip), CALL_WALL_ROLL / PUT_WALL_ROLL (walls, rolling),
NODE_SIGN_FLIP (sign), NODE_SURGE / NODE_FADE (lifecycle), KING_CHANGE (king), WALL_TEST_HOLD / WALL_TEST_BREAK (walls),
AIR_POCKET (airpocket: spot between nodes with no top-5 strike within 1.0), REGIME_SHIFT (regime).
Price-only (always): PDH/PDL BREAK/REJECT/RETEST (pdhpdl), OR_BREAK (opening range 9:30-10:00, concept orb),
THIRD_TAP (taps: 3rd+ touch of same level = avoid), MIDPOINT (midpoint: mid between PDH/PDL or between nodes = avoid),
LATE_DAY (charm: after 15:00).

### Concepts (learning path, level 1->5)
1 gex (+GEX brakes/pins, -GEX accelerates), 1 regime, 2 flip, 2 walls, 2 king, 3 gatekeeper, 3 airpocket,
3 lifecycle (fresh/tested/delivered/decaying; taps), 3 taps, 4 rolling (never fade rolling wall), 4 sign,
4 pdhpdl, 4 orb, 5 midpoint, 5 charm, 5 aplus (A+ = location + fresh strong node + >=3:1 R:R).
Source glossary: docs/gex_concepts.md.

### Grading (score 0-100)
Factors: at key level (PDH/PDL/wall/king/flip within 0.15%), regime agrees with trade type (fade in +GEX, follow in -GEX),
fresh level (tap 1-2), R:R >= 3 to next level, not midpoint, not after 15:30, trend of day agrees.
A >= 80, B 60-79, C 40-59, AVOID < 40 or any hard-avoid (3rd tap, midpoint, R:R<1.5).
Outcome: fwd moves from 1m closes; WIN if target hit before stop within 60 min.
