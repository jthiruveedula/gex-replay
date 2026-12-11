"""Backtest of the "SPY Intraday Journal Levels" indicator rules on stored 1m candles.

Rules mirror the indicator spec:
  OR = 9:30-10:00 ET high/low; PDC; MID = (PDH+PDL)/2 with chop band +/-0.05%;
  round numbers step ~0.35% of price ($5 on SPY);
  tap = bar reaches level within 0.03% while previous close on the other side,
        max one per level per 15 min; tap 3+ = "avoid";
  bias UP = close > MID and > ORH; DOWN = close < MID and < ORL; else wait;
  late session 15:00-16:00.

Each rule is scored against a baseline and against smoother variants
(buffers, confirmation closes, hysteresis). Output: data/backtest_indicator.json
plus a text report on stdout. Sample is small (about 9 full sessions): read
rates as directional, not significant.
"""
import json, random, sqlite3, statistics as st
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "gex.sqlite"
OUT = ROOT / "data" / "backtest_indicator.json"
ET = ZoneInfo("America/New_York")
HORIZON = 30          # minutes to judge a reaction
MOVE = 0.0010         # 0.10% decides hold vs break


def load():
    con = sqlite3.connect(DB)
    lv = {r[0]: dict(pdh=r[2], pdl=r[3], pdc=r[4]) for r in con.execute("select * from day_levels")}
    days = {}
    for t, day, o, h, l, c in con.execute("select t,day,o,h,l,c from candles_1m where rth=1 order by t"):
        d = datetime.fromtimestamp(t / 1000, ET)
        days.setdefault(day, []).append(dict(m=d.hour * 60 + d.minute, o=o, h=h, l=l, c=c))
    out = []
    for day, bars in sorted(days.items()):
        if day not in lv or len(bars) < 350:   # skip half days / missing prior
            continue
        orb = [b for b in bars if b["m"] < 600]
        L = lv[day]
        L.update(orh=max(b["h"] for b in orb), orl=min(b["l"] for b in orb),
                 mid=(L["pdh"] + L["pdl"]) / 2)
        out.append(dict(day=day, bars=bars, lv=L))
    return out


def react(bars, i, level, side):
    """side=+1: approached from below (level is resistance). Returns hold/break/none."""
    for b in bars[i + 1:i + 1 + HORIZON]:
        if side > 0:
            if b["h"] >= level * (1 + MOVE): return "break"
            if b["l"] <= level * (1 - MOVE): return "hold"
        else:
            if b["l"] <= level * (1 - MOVE): return "break"
            if b["h"] >= level * (1 + MOVE): return "hold"
    return "none"


def taps(bars, level, tol=0.0003, cool=15, start=600):
    res, last, n = [], -99, 0
    for i in range(1, len(bars)):
        b, pc = bars[i], bars[i - 1]["c"]
        if b["m"] < start or b["m"] - last < cool:
            continue
        side = 1 if pc < level else -1
        reach = b["h"] >= level * (1 - tol) if side > 0 else b["l"] <= level * (1 + tol)
        if reach:
            n += 1; last = b["m"]
            res.append(dict(n=n, outcome=react(bars, i, level, side)))
    return res


def rate(rows):
    dec = [r for r in rows if r["outcome"] != "none"]
    return dict(n=len(rows), decided=len(dec),
                hold=round(sum(r["outcome"] == "hold" for r in dec) / len(dec), 3) if dec else None)


def study_taps(days, tol=0.0003, cool=15):
    by = {}
    rng = random.Random(7)
    for d in days:
        L, bars = d["lv"], d["bars"]
        px = bars[0]["o"]
        step = 5 if px < 2000 else 25
        rounds = [round(px / step) * step + k * step for k in (-2, -1, 1, 2)]
        named = dict(ORH=[L["orh"]], ORL=[L["orl"]], PDC=[L["pdc"]], MID=[L["mid"]], ROUND=rounds,
                     RANDOM=[px * (1 + rng.uniform(-0.008, 0.008)) for _ in range(6)])
        for k, levels in named.items():
            for lvl in levels:
                by.setdefault(k, []).extend(taps(bars, lvl, tol, cool))
    out = {k: rate(v) for k, v in by.items()}
    real = [r for k, v in by.items() if k not in ("RANDOM",) for r in v]
    out["tap1_2"] = rate([r for r in real if r["n"] <= 2])
    out["tap3plus"] = rate([r for r in real if r["n"] >= 3])
    return out


def study_orb(days, buf=0.0, confirm=1):
    """First breakout after 10:00. Win = +1 OR-width before back through opposite... simplified:
    MFE / MAE over 60 min and whether target (0.5 x OR width) hits before stop (re-enter OR mid)."""
    rows = []
    for d in days:
        L, bars = d["lv"], d["bars"]
        w = L["orh"] - L["orl"]
        streak_up = streak_dn = 0
        for i, b in enumerate(bars):
            if b["m"] < 600:
                continue
            streak_up = streak_up + 1 if b["c"] > L["orh"] * (1 + buf) else 0
            streak_dn = streak_dn + 1 if b["c"] < L["orl"] * (1 - buf) else 0
            side = 1 if streak_up >= confirm else -1 if streak_dn >= confirm else 0
            if not side:
                continue
            e = b["c"]; tgt = e + side * 0.5 * w; stop = (L["orh"] + L["orl"]) / 2
            fwd = bars[i + 1:i + 61]
            mfe = max((side * (x["h"] - e) if side > 0 else side * (x["l"] - e)) for x in fwd) if fwd else 0
            mae = min((side * (x["l"] - e) if side > 0 else side * (x["h"] - e)) for x in fwd) if fwd else 0
            out = "time"
            for x in fwd:
                if (side > 0 and x["l"] <= stop) or (side < 0 and x["h"] >= stop): out = "stop"; break
                if (side > 0 and x["h"] >= tgt) or (side < 0 and x["l"] <= tgt): out = "target"; break
            r60 = side * (fwd[-1]["c"] - e) if fwd else 0
            rows.append(dict(day=d["day"], side=side, min=b["m"], outcome=out,
                             mfe_bp=round(mfe / e * 1e4, 1), mae_bp=round(mae / e * 1e4, 1),
                             r60_bp=round(r60 / e * 1e4, 1)))
            break
    n = len(rows)
    return dict(n=n, target=sum(r["outcome"] == "target" for r in rows),
                stop=sum(r["outcome"] == "stop" for r in rows),
                avg_r60_bp=round(st.mean(r["r60_bp"] for r in rows), 1) if rows else None,
                avg_mfe_bp=round(st.mean(r["mfe_bp"] for r in rows), 1) if rows else None,
                avg_mae_bp=round(st.mean(r["mae_bp"] for r in rows), 1) if rows else None,
                trades=rows)


def study_bias(days, buf=0.0, hold=1):
    """Bias per minute with optional buffer + hysteresis (state must persist `hold` closes).
    Scored every 15 min after 10:00 vs next-30-min return sign. Also counts flips/day."""
    hits = tot = flips = 0
    fwd_bp = []
    for d in days:
        L, bars = d["lv"], d["bars"]
        state, pend, cnt, prev = 0, 0, 0, 0
        for i, b in enumerate(bars):
            if b["m"] < 600:
                continue
            c = b["c"]
            raw = 1 if c > L["mid"] * (1 + buf) and c > L["orh"] * (1 + buf) else \
                 -1 if c < L["mid"] * (1 - buf) and c < L["orl"] * (1 - buf) else 0
            cnt = cnt + 1 if raw == pend else 1
            pend = raw
            if cnt >= hold:
                state = raw
            if state != prev:
                flips += 1; prev = state
            if (b["m"] - 600) % 15 == 0 and state and i + 30 < len(bars):
                r = bars[i + 30]["c"] - c
                tot += 1; hits += (r * state > 0); fwd_bp.append(state * r / c * 1e4)
    return dict(calls=tot, hit=round(hits / tot, 3) if tot else None,
                avg_fwd_bp=round(st.mean(fwd_bp), 1) if fwd_bp else None,
                flips_per_day=round(flips / len(days), 1))


def study_late(days):
    same = 0
    for d in days:
        b = d["bars"]
        at15 = next(x for x in b if x["m"] >= 900)["c"]
        same += (at15 - b[0]["o"]) * (b[-1]["c"] - at15) > 0
    return dict(days=len(days), late_continues_day_trend=same)


def main():
    days = load()
    rep = dict(days=[d["day"] for d in days], horizon_min=HORIZON, move_pct=MOVE * 100)
    rep["taps"] = {f"tol{t}_cool{c}": study_taps(days, t, c)
                   for t, c in ((0.0003, 15), (0.0005, 15), (0.0003, 30), (0.0002, 10))}
    rep["orb"] = {f"buf{b}_confirm{k}": study_orb(days, b, k)
                  for b, k in ((0, 1), (0, 2), (0, 3), (0.0005, 1), (0.0005, 2), (0.001, 2))}
    rep["bias"] = {f"buf{b}_hold{h}": study_bias(days, b, h)
                   for b, h in ((0, 1), (0, 3), (0, 5), (0.0005, 3), (0.001, 5))}
    rep["late"] = study_late(days)
    OUT.write_text(json.dumps(rep, indent=1))

    print("days", len(days), days[0]["day"], "..", days[-1]["day"])
    print("\nTAPS (hold rate = reversed 0.10% before breaking 0.10%, 30m)")
    for k, v in rep["taps"].items():
        print(" ", k, {n: (r["decided"], r["hold"]) for n, r in v.items()})
    print("\nOR BREAKOUT (first after 10:00; target 0.5x OR width vs stop OR mid; 60m)")
    for k, v in rep["orb"].items():
        print(" ", k, {x: v[x] for x in v if x != "trades"})
    print("\nBIAS (scored every 15m vs next 30m)")
    for k, v in rep["bias"].items():
        print(" ", k, v)
    print("\nLATE", rep["late"])


if __name__ == "__main__":
    main()
