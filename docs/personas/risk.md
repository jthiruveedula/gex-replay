# Risk persona: edge vs noise

## 1. What is wrong with the current grading and playbook

- **The score is not a probability.** Weights (20/20/15/20/10/5/10) are hand-picked, never fit. "A/B = 0 of 19" proves the weights are anti-informative, yet the UI still shows a confident letter.
- **Stops are inside the noise.** Stop = level minus 0.1% (~0.5-1 pt on SPY) on 3-minute bars. Normal bar range exceeds that, so stops get run before the thesis plays. That is a stop-placement bug, not "the level failed".
- **R:R is circular.** Target = nearest other level, or an assumed 3x risk. Tiny risk makes R:R >= 3 trivially true, so the factor selects the tightest stops (6% win vs 20%). It is measuring stop tightness.
- **Score and hard gates overlap.** "AVOID" (taps>=3, midpoint, R:R<1.5) holds 115 of 140 setups. It is the default bucket, not a warning. 15% win with +0.06 pt avg is no evidence the filter "kept you out of weak trades".
- **Win rate is the wrong unit.** Ignoring payoff size, no R-expectancy, no confidence intervals. 0/14 has a 95% upper bound near 23%; 6/8 has a lower bound near 35%. Neither is a finding.
- **Overlapping, non-independent samples.** 76 THIRD_TAP rows, 16 MIDPOINT are the same few swings across about 8 days. Effective n is days and swings, not rows.
- **Keep/avoid text** triggers on 5+ samples with 0.1 thresholds, which is p-hacking across ~15 slices. Expect false positives.
- **Regime is "unknown" half-credit** with no GEX. The 0.1-0.2 factor "agrees" noise is graded as signal.
- **Check lookahead:** `outcome()` scans from the entry bar `bisect_left(t, te)`. Confirm the entry bar is not the bar whose close set entry (its high/low would pre-date the fill).

## 2. Better confidence model

- **Unit = R, with structural stops.** Stop = max(1.0 x ATR14(3m), beyond the last swing/level by 0.25 x ATR). Fixed targets at 1R/2R plus 30-min time exit. Record `R_realized`, never just WIN/LOSS.
- **Metrics per bucket:** n, days covered, mean R, median R, win%, profit factor, 95% bootstrap CI on mean R (resample by day), MFE/MAE in R, MFE/MAE ratio, time-to-MFE.
- **Condition on:** setup kind x time-of-day (open 9:30-10:30, mid, power hour) x day-type-so-far (no lookahead) x fade/follow x tap count.
- **Minimum sample:** n >= 30 and >= 5 distinct days to show a verdict; n 10-29 = "Anecdotal" (grey); under 10 = hide the percentage, show "n=7, no read". Never rank buckets with n < 30.
- **Shrinkage:** display shrunk mean R = (n x mean) / (n + 20), pulling thin buckets to 0.
- **Multiple testing:** with ~15 slices, require CI lower bound > 0 after Bonferroni, else label "unproven".
- **Uncertainty visually:** always draw CI whiskers; fade opacity with 1/sqrt(n); stamp n on every mark.

## 3. Traffic-light decision card

Inputs available now: setup kind, tap count, time, ATR from bars, day-type so far, entry distance to nearest other level, bucket stats.

- **RED (sit out) if any:** taps >= 3; entry within 0.0005 x price of a midpoint; time >= 15:30 or < 09:45; day type so far WHIPSAW; stop distance < 0.8 x ATR14; bucket n >= 30 and CI upper bound on mean R < 0.
- **GREEN (size up, max 1R base x1.5) only if all:** bucket n >= 30 over >= 5 days and 95% CI lower bound on mean R > 0; stop >= 1.0 x ATR structural; kind in a bucket with mean R >= +0.25; trade direction agrees with day-type-so-far (follow on TREND, fade on RANGE); not RED.
- **AMBER (half size or watch):** everything else, including all buckets under n < 30. Today this means everything except OR_BREAK, which sits at n=8 and is therefore AMBER, not GREEN.
- Card shows: light, one-line reason, bucket n/days, mean R with CI, and the one rule that triggered.

## 4. Signature visuals

1. **Expectancy forest plot:** each bucket a row, dot = mean R, bar = 95% CI, zero line bold, dot opacity by n. Edge exists only where the whole bar clears zero.
2. **Null-band equity fan:** cumulative R of the bucket's trades vs 1,000 shuffled-direction random paths (grey cone). If the line stays in the cone, it is noise, and the cone makes that obvious.
3. **MFE/MAE scatter per setup:** x = MAE in R, y = MFE in R, 1R and 2R guide lines, stop-run trades coloured by "MFE reached 1R after stopping". It exposes the "stop too tight" pattern directly and shows whether a wider stop turns losses into winners.
