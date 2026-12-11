"""Build SQLite analytics DB + site/data.json from raw GEX captures.

Inputs (data/raw/):
  candles_1m_*.json          list of 1m bars {t,o,h,l,c,v,n,vw}
  gex_capture*.json     {url: response_text} bundle of captured API responses
Outputs:
  data/gex.sqlite
  site/data.json
"""
import json, re, sqlite3, sys
from collections import defaultdict
from datetime import datetime, time as dtime
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import ROUTES, raw_prefix  # noqa: E402

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SITE_FROM = "2026-12-01"
DB = ROOT / "data" / "gex.sqlite"
SITE = ROOT / "site" / "data.json"
SYMBOL = "SPY"
RTH_OPEN, RTH_CLOSE = dtime(9, 30), dtime(16, 0)


def et(ms):
    return datetime.fromtimestamp(ms / 1000, ET)


# ---------- load raw ----------
def load_candles():
    bars = {}
    for p in sorted(RAW.glob("candles_1m_*.json")):
        for b in json.loads(p.read_text()):
            if None not in (b.get("o"), b.get("h"), b.get("l"), b.get("c")):
                bars[b["t"]] = b
    return bars


def load_bundles():
    cap = {}
    for p in sorted(RAW.glob("gex_capture*.json")):
        cap.update(json.loads(p.read_text()))
    # per-request files written by receiver.py (newer than the bundle, so they win)
    pre = raw_prefix("gex_series")
    for p in sorted(RAW.glob(pre + "*.json")):
        query = p.stem[len(pre):].rsplit("_", 1)[0]
        cap["local:" + ROUTES["gex_series"] + "?" + query] = p.read_text()
    return cap


def parse(cap):
    gex, flow_trades, flow_minute, darkpool, pdhl, extra_bars = {}, [], [], [], [], {}
    for url, text in cap.items():
        if "cursor=" in url:
            continue
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        try:
            j = json.loads(text)
        except Exception:
            continue
        path = urlparse(url).path
        if path.endswith(ROUTES["gex_series"]) and isinstance(j, dict) and j.get("snapshots"):
            gex[j["date"]] = j
        elif path.endswith(ROUTES["candles"] + "/session") or (path.endswith(ROUTES["candles"]) and q.get("limit") != "1"):
            for b in j.get("bars", []):
                if None not in (b.get("o"), b.get("h"), b.get("l"), b.get("c")):
                    extra_bars[b["t"]] = b
        elif path.endswith(ROUTES["darkpool"]):
            darkpool = j.get("levels", [])
        elif path.endswith(ROUTES["prior_day"]):
            pdhl.append(j)
        elif path.endswith(ROUTES["flow"]):
            rows = j if isinstance(j, list) else j.get("trades") or j.get("data") or j.get("minutes") or []
            if q.get("summary") == "minute":
                flow_minute += rows
            else:
                for r in rows:
                    r["_side_filter"] = q.get("side", "")
                flow_trades += rows
    return gex, flow_trades, flow_minute, darkpool, pdhl, extra_bars


# ---------- derive ----------
def resample(bars1, minutes=3):
    out = {}
    for t in sorted(bars1):
        b = bars1[t]
        k = t - t % (minutes * 60_000)
        o = out.get(k)
        if o is None:
            out[k] = dict(t=k, o=b["o"], h=b["h"], l=b["l"], c=b["c"], v=b["v"] or 0)
        else:
            o["h"] = max(o["h"], b["h"]); o["l"] = min(o["l"], b["l"]); o["c"] = b["c"]; o["v"] += b["v"] or 0
    return out


def rth(t):
    x = et(t).time()
    return RTH_OPEN <= x < RTH_CLOSE


def prior_day_levels(bars1):
    by_day = defaultdict(list)
    for t, b in bars1.items():
        if rth(t):
            by_day[et(t).date().isoformat()].append(b)
    days = sorted(by_day)
    lv = {}
    for i, d in enumerate(days):
        if i == 0:
            continue
        p = by_day[days[i - 1]]
        lv[d] = dict(pdh=max(b["h"] for b in p), pdl=min(b["l"] for b in p),
                     pdc=sorted(p, key=lambda b: b["t"])[-1]["c"], prev=days[i - 1])
    return lv


def estimate_flip(values, spot):
    """The source flip estimate can be a placeholder (50). Estimate the flip from the top-5 nodes:
    sort by strike, find the sign changes between adjacent strikes, interpolate by |gex| and keep
    the crossing nearest spot. Rounded to 0.25 so the line does not jitter. None if all one sign."""
    pts = sorted((v["strike"], v["gex"]) for v in values if v.get("gex"))
    best = None
    for (k1, g1), (k2, g2) in zip(pts, pts[1:]):
        if (g1 < 0) != (g2 < 0):
            x = k1 + (k2 - k1) * abs(g1) / (abs(g1) + abs(g2))
            if best is None or (spot and abs(x - spot) < abs(best - spot)):
                best = x
    return None if best is None else round(best * 4) / 4


def gex_rows(gex):
    snaps, levels = [], []
    for d, j in sorted(gex.items()):
        for s in j["snapshots"]:
            ts = int(datetime.fromisoformat(s["timestamp"]).replace(tzinfo=ET).timestamp() * 1000)
            sm = s.get("summary") or {}
            spot = s.get("spotPrice")
            flip = sm.get("gammaFlipEstimate")
            if flip is not None and spot and abs(flip - spot) / spot > 0.1:
                flip = None  # placeholder values (e.g. 50) are not real flip levels
            if flip is None:
                flip = estimate_flip(s.get("values", []), spot)
            snaps.append(dict(date=d, ts=ts, spot=spot, call_wall=sm.get("callWall"),
                              put_wall=sm.get("putWall"), flip=flip))
            for rank, v in enumerate(s.get("values", []), 1):
                levels.append(dict(date=d, ts=ts, rank=rank, strike=v["strike"], gex=v["gex"]))
    smooth_flip(snaps)
    return snaps, levels


def smooth_flip(snaps, n=9):
    """Rolling median of the last n flip estimates per day (about 9 min) so the line does not jump
    every snapshot. A snapshot with no estimate stays None."""
    hist = {}
    for s in snaps:
        h = hist.setdefault(s["date"], [])
        if s["flip"] is None:
            continue
        h.append(s["flip"])
        w = sorted(h[-n:])
        s["flip"] = round(w[len(w) // 2] * 4) / 4


def heatmap_changes(snaps, levels, min_rel=0.25):
    """Points where the GEX heat map shifts: wall moves, flip moves, top-5 strike set changes,
    sign flips and large relative GEX changes on a strike that stays in the top 5."""
    by_ts = defaultdict(dict)
    for l in levels:
        by_ts[(l["date"], l["ts"])][l["strike"]] = l["gex"]
    out, prev = [], None
    for s in snaps:
        key = (s["date"], s["ts"])
        cur = by_ts.get(key, {})
        if prev and prev["date"] == s["date"]:
            pk = (prev["date"], prev["ts"])
            pv = by_ts.get(pk, {})
            for f, label in (("call_wall", "CALL_WALL"), ("put_wall", "PUT_WALL"), ("flip", "FLIP")):
                if s[f] is not None and prev[f] is not None and s[f] != prev[f]:
                    out.append(dict(date=s["date"], ts=s["ts"], kind=label, strike=s[f],
                                    old=prev[f], new=s[f], spot=s["spot"]))
            for k in set(cur) - set(pv):
                out.append(dict(date=s["date"], ts=s["ts"], kind="NEW_TOP5", strike=k, old=None, new=cur[k], spot=s["spot"]))
            for k in set(pv) - set(cur):
                out.append(dict(date=s["date"], ts=s["ts"], kind="DROP_TOP5", strike=k, old=pv[k], new=None, spot=s["spot"]))
            for k in set(cur) & set(pv):
                a, b = pv[k], cur[k]
                if a and b and (a > 0) != (b > 0):
                    out.append(dict(date=s["date"], ts=s["ts"], kind="SIGN_FLIP", strike=k, old=a, new=b, spot=s["spot"]))
                elif a and abs(b - a) / abs(a) >= min_rel:
                    out.append(dict(date=s["date"], ts=s["ts"], kind="GEX_SURGE" if abs(b) > abs(a) else "GEX_FADE",
                                    strike=k, old=a, new=b, spot=s["spot"]))
        prev = s
    return out


def ema(vals, n):
    k, e, out = 2 / (n + 1), None, []
    for v in vals:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def signals(day_bars, lv, snaps_day):
    """Rule-based example entries/exits for review (not advice).
    Long: 3m close reclaims PDL / put wall after trading below it, or breaks above PDH with
    close above VWAP. Short: mirror at PDH / call wall. Exit: next key level, opposite VWAP close,
    or end of session."""
    if not day_bars:
        return []
    pv = cv = 0.0
    vwap = []
    for b in day_bars:
        tp = (b["h"] + b["l"] + b["c"]) / 3
        pv += tp * (b["v"] or 1); cv += b["v"] or 1
        vwap.append(pv / cv)
    si = 0
    out, pos = [], None
    for i, b in enumerate(day_bars):
        while si + 1 < len(snaps_day) and snaps_day[si + 1]["ts"] <= b["t"]:
            si += 1
        g = snaps_day[si] if snaps_day and snaps_day[si]["ts"] <= b["t"] else {}
        sup = [x for x in (lv.get("pdl"), g.get("put_wall")) if x]
        res = [x for x in (lv.get("pdh"), g.get("call_wall")) if x]
        if i == 0:
            continue
        p = day_bars[i - 1]
        if pos is None:
            for s in sup:
                if p["l"] < s <= b["c"] and b["c"] > vwap[i] * 0.999:
                    pos = dict(side="LONG", entry=b["c"], t=b["t"], why=f"reclaim {s}"); break
            if pos is None and lv.get("pdh") and p["c"] <= lv["pdh"] < b["c"] and b["c"] > vwap[i]:
                pos = dict(side="LONG", entry=b["c"], t=b["t"], why=f"PDH break {lv['pdh']:.2f}")
            if pos is None:
                for r in res:
                    if p["h"] > r >= b["c"] and b["c"] < vwap[i] * 1.001:
                        pos = dict(side="SHORT", entry=b["c"], t=b["t"], why=f"reject {r}"); break
            if pos is None and lv.get("pdl") and p["c"] >= lv["pdl"] > b["c"] and b["c"] < vwap[i]:
                pos = dict(side="SHORT", entry=b["c"], t=b["t"], why=f"PDL break {lv['pdl']:.2f}")
            if pos:
                out.append(dict(t=b["t"], kind="ENTRY", side=pos["side"], price=b["c"], why=pos["why"]))
        else:
            last = i == len(day_bars) - 1
            if pos["side"] == "LONG":
                tgt = min([r for r in res if r > pos["entry"]] or [None], key=lambda x: x or 1e9)
                hit = tgt and b["h"] >= tgt
                stop = b["c"] < vwap[i] and b["c"] < pos["entry"]
            else:
                tgt = max([s for s in sup if s < pos["entry"]] or [None], key=lambda x: x or -1e9)
                hit = tgt and b["l"] <= tgt
                stop = b["c"] > vwap[i] and b["c"] > pos["entry"]
            if hit or stop or last:
                px = tgt if hit else b["c"]
                pnl = (px - pos["entry"]) * (1 if pos["side"] == "LONG" else -1)
                why = "target" if hit else ("VWAP stop" if stop else "EOD")
                out.append(dict(t=b["t"], kind="EXIT", side=pos["side"], price=px, why=why, pnl=round(pnl, 2)))
                pos = None
    return out


# ---------- write ----------
SCHEMA = """
CREATE TABLE candles_1m(t INTEGER PRIMARY KEY, day TEXT, o REAL, h REAL, l REAL, c REAL, v REAL, rth INTEGER);
CREATE TABLE candles_3m(t INTEGER PRIMARY KEY, day TEXT, o REAL, h REAL, l REAL, c REAL, v REAL, rth INTEGER);
CREATE TABLE day_levels(day TEXT PRIMARY KEY, prev_day TEXT, pdh REAL, pdl REAL, pdc REAL);
CREATE TABLE gex_snapshots(day TEXT, ts INTEGER, spot REAL, call_wall REAL, put_wall REAL, flip REAL, PRIMARY KEY(day, ts));
CREATE TABLE gex_levels(day TEXT, ts INTEGER, rank INTEGER, strike REAL, gex REAL, PRIMARY KEY(day, ts, rank));
CREATE TABLE heatmap_changes(day TEXT, ts INTEGER, kind TEXT, strike REAL, old REAL, new REAL, spot REAL);
CREATE TABLE darkpool_levels(rank INTEGER PRIMARY KEY, price REAL, notional REAL, trade_count INTEGER, latest_trade_date TEXT);
CREATE TABLE flow_trades(json TEXT);
CREATE TABLE flow_minute(json TEXT);
CREATE TABLE pdh_pdl_reactions(day TEXT, t INTEGER, level TEXT, price REAL, reaction TEXT);
CREATE TABLE signals(day TEXT, t INTEGER, kind TEXT, side TEXT, price REAL, why TEXT, pnl REAL);
"""


def reactions(day_bars, lv):
    """Per 3m bar: TOUCH_REJECT (wick through, close back), BREAK (close through), RETEST (break then touch from other side)."""
    out = []
    for name in ("pdh", "pdl"):
        L = lv.get(name)
        if not L:
            continue
        broken = None
        for i in range(1, len(day_bars)):
            p, b = day_bars[i - 1], day_bars[i]
            above_prev, above = p["c"] > L, b["c"] > L
            if above_prev != above:
                broken = "up" if above else "down"
                out.append((b["t"], name.upper(), L, "BREAK_UP" if above else "BREAK_DOWN"))
            elif b["l"] <= L <= b["h"]:
                if broken:
                    out.append((b["t"], name.upper(), L, "RETEST_HOLD"))
                else:
                    out.append((b["t"], name.upper(), L, "REJECT" if (name == "pdh") == (b["c"] < L) else "TOUCH"))
    return out


def main():
    bars1 = load_candles()
    cap = load_bundles()
    gex, flow_trades, flow_minute, darkpool, _, extra = parse(cap)
    bars1.update(extra)
    bars3 = resample(bars1)
    lv = prior_day_levels(bars1)
    snaps, levels = gex_rows(gex)
    changes = heatmap_changes(snaps, levels)

    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    day = lambda t: et(t).date().isoformat()
    con.executemany("INSERT INTO candles_1m VALUES(?,?,?,?,?,?,?,?)",
                    [(b["t"], day(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"], int(rth(b["t"]))) for b in bars1.values()])
    con.executemany("INSERT INTO candles_3m VALUES(?,?,?,?,?,?,?,?)",
                    [(b["t"], day(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"], int(rth(b["t"]))) for b in bars3.values()])
    con.executemany("INSERT INTO day_levels VALUES(?,?,?,?,?)", [(d, x["prev"], x["pdh"], x["pdl"], x["pdc"]) for d, x in lv.items()])
    con.executemany("INSERT INTO gex_snapshots VALUES(:date,:ts,:spot,:call_wall,:put_wall,:flip)", snaps)
    con.executemany("INSERT OR REPLACE INTO gex_levels VALUES(:date,:ts,:rank,:strike,:gex)", levels)
    con.executemany("INSERT INTO heatmap_changes VALUES(:date,:ts,:kind,:strike,:old,:new,:spot)", changes)
    con.executemany("INSERT INTO darkpool_levels VALUES(?,?,?,?,?)",
                    [(l["rank"], l["price"], l.get("notional"), l.get("tradeCount"), l.get("latestTradeDate")) for l in darkpool])
    con.executemany("INSERT INTO flow_trades VALUES(?)", [(json.dumps(r),) for r in flow_trades])
    con.executemany("INSERT INTO flow_minute VALUES(?)", [(json.dumps(r),) for r in flow_minute])

    site_days = {}
    days = sorted(d for d in {day(t) for t in bars3} if d >= SITE_FROM)
    for d in days:
        db3 = [b for t, b in sorted(bars3.items()) if day(t) == d]
        rb = [b for b in db3 if rth(b["t"])]
        sd = [s for s in snaps if s["date"] == d]
        L = lv.get(d, {})
        reac = reactions(rb, L)
        sig = signals(rb, L, sd)
        con.executemany("INSERT INTO pdh_pdl_reactions VALUES(?,?,?,?,?)", [(d, *r) for r in reac])
        con.executemany("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",
                        [(d, s["t"], s["kind"], s["side"], s["price"], s["why"], s.get("pnl")) for s in sig])
        lvl_by_ts = defaultdict(list)
        for l in levels:
            if l["date"] == d:
                lvl_by_ts[l["ts"]].append([l["strike"], l["gex"]])
        site_days[d] = dict(
            bars=[[b["t"] // 1000, b["o"], b["h"], b["l"], b["c"], round(b["v"])] for b in db3],
            levels=L,
            gex=[[s["ts"] // 1000, s["spot"], s["call_wall"], s["put_wall"], s["flip"], lvl_by_ts.get(s["ts"], [])] for s in sd],
            changes=[[c["ts"] // 1000, c["kind"], c["strike"], c["old"], c["new"]] for c in changes if c["date"] == d],
            reactions=[[t // 1000, n, p, r] for t, n, p, r in reac],
            signals=[[s["t"] // 1000, s["kind"], s["side"], s["price"], s["why"], s.get("pnl")] for s in sig],
        )
    con.commit()
    SITE.parent.mkdir(parents=True, exist_ok=True)
    SITE.write_text(json.dumps(dict(symbol=SYMBOL, darkpool=[[l["price"], l.get("notional")] for l in darkpool],
                                    days=site_days), separators=(",", ":")))
    summary = {r[0]: r[1] for r in con.execute(
        "SELECT 'candles_3m', count(*) FROM candles_3m UNION ALL SELECT 'gex_snapshots', count(*) FROM gex_snapshots "
        "UNION ALL SELECT 'heatmap_changes', count(*) FROM heatmap_changes UNION ALL SELECT 'signals', count(*) FROM signals "
        "UNION ALL SELECT 'flow_trades', count(*) FROM flow_trades UNION ALL SELECT 'reactions', count(*) FROM pdh_pdl_reactions")}
    print("days", days, "gex days", sorted(gex), summary)


if __name__ == "__main__":
    main()
