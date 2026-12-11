#!/usr/bin/env python3
"""Build site/journal.json (concept lessons, callouts, chapters, graded setups, stats) from data/gex.sqlite.

Read-only on the DB. Price-only path always works; GEX callouts appear only when gex_snapshots has rows.
Spec: docs/JOURNAL_SPEC.md
"""
import argparse, json, random, sqlite3, sys
from bisect import bisect_left, bisect_right
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_db import et, SITE_FROM, SYMBOL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "gex.sqlite"
OUT = ROOT / "site" / "journal.json"

C_POS, C_NEG, C_FLIP, C_WALL, C_PDH, C_PDL, C_NEU = "#22d3ee", "#d946ef", "#f59e0b", "#c084fc", "#4ade80", "#f87171", "#94a3b8"
CAP = 25
DEDUPE_S = 9 * 60
FLIP_MIN = 100  # The source sends a placeholder flip of 50 when it has none
BOOT_N, BOOT_SEED, MIN_N = 1000, 7, 30
TIER1_KINDS = {"KING_CHANGE", "NODE_SIGN_FLIP", "CALL_WALL_ROLL", "PUT_WALL_ROLL", "AIR_POCKET", "FLIP_CROSS_UP",
               "FLIP_CROSS_DOWN", "FLIP_MIGRATE", "NODE_SURGE", "NODE_FADE", "REGIME_SHIFT", "WALL_TEST_BREAK", "WALL_TEST_HOLD",
               "GATEKEEPER_HOLD", "GATEKEEPER_BREAK", "POCKET_RUN", "KING_LEADS"}
DYN_KINDS = {"GATEKEEPER_HOLD", "GATEKEEPER_BREAK", "POCKET_RUN", "KING_LEADS"}
DYN_CAP = 12
SEV_RANK = {"go": 0, "avoid": 0, "warn": 0, "info": 1}

CONCEPTS = [
    dict(id="gex", level=1, title="Gamma Exposure (GEX)", color=C_POS,
         simple="Option dealers hedge by trading the stock, and how they hedge depends on their gamma. Positive GEX makes them lean against moves (brakes); negative GEX makes them chase moves (accelerator).",
         rule="Check the sign of GEX around spot first: positive means expect pins and chop, negative means expect momentum and overshoots.",
         avoid="Do not treat a tiny node as a wall; size matters more than color."),
    dict(id="regime", level=1, title="Market Regime", color=C_NEU,
         simple="The regime is whether the big picture is positive gamma (calm, mean-reverting) or negative gamma (fast, trending). It tells you which playbook to open.",
         rule="Positive regime: fade the edges with tight targets. Negative regime: follow momentum with wider targets and smaller size.",
         avoid="Do not fade a trend in negative gamma, and do not chase breakouts in positive gamma."),
    dict(id="flip", level=2, title="Gamma Flip", color=C_FLIP,
         simple="The flip is the price where total GEX changes sign. Above it the market tends to be calm; below it moves tend to speed up.",
         rule="A close back above the flip is a bullish reclaim; losing it is a warning that moves can accelerate down.",
         avoid="Skip trades when price is just chopping around the flip with no clean close on either side."),
    dict(id="walls", level=2, title="Call and Put Walls", color=C_WALL,
         simple="The call wall is the big node above price that often acts like a ceiling; the put wall is the big node below that often acts like a floor.",
         rule="Fade the first or second test of a wall with a stop just beyond it; stand aside if price closes through it.",
         avoid="Do not fade a wall that is moving in the trade's direction, or one already tested several times."),
    dict(id="king", level=2, title="King Node", color=C_WALL,
         simple="The king node is the strike with the largest absolute GEX. Price is often pulled toward it, especially into the close.",
         rule="Trade around the king node (toward it, or fade away from it) rather than through it.",
         avoid="Do not expect a clean breakout straight through the king node."),
    dict(id="gatekeeper", level=3, title="Gatekeeper", color=C_WALL,
         simple="A gatekeeper is a node sitting between price and the king node. It decides whether price can continue toward the bigger target.",
         rule="If the gatekeeper holds, expect a stall; if it breaks with a close, the path to the king opens.",
         avoid="Do not hold for the king node while a strong gatekeeper is still intact."),
    dict(id="airpocket", level=3, title="Air Pocket", color=C_NEG,
         simple="An air pocket is a stretch of price with very little GEX. With nothing to slow it down, price can move through it quickly.",
         rule="Treat it as a path to the next node, not as a place to enter; size to the next node.",
         avoid="Do not enter in the middle of an air pocket with no nearby level for a stop."),
    dict(id="lifecycle", level=3, title="Node Lifecycle", color=C_NEU,
         simple="Nodes go through stages: fresh, tested, delivered, then decaying. A growing node shows fresh interest; a shrinking one means hedges are being unwound.",
         rule="Prefer fresh nodes that are getting bigger. Take profit when a node has delivered its move.",
         avoid="Do not lean on a node that is fading fast."),
    dict(id="taps", level=3, title="Taps (Touch Count)", color=C_NEU,
         simple="Each time price touches a level it uses some of the level's strength. The first touch is strongest, the second weaker, and the third or later is often spent.",
         rule="Prefer the first or second touch of a level.",
         avoid="Do not fade the third or later touch of the same level."),
    dict(id="rolling", level=4, title="Rolling Walls", color=C_WALL,
         simple="When the call or put wall keeps stepping up or down through the day, the market is trending and dealers are repositioning along with it.",
         rule="Trail behind a rolling wall in the trend direction.",
         avoid="Never fade a wall that is rolling away from you."),
    dict(id="sign", level=4, title="Node Sign Flip", color=C_NEG,
         simple="Sometimes a node changes from positive to negative GEX or the reverse. A support or resistance that was working can stop working or turn into the opposite.",
         rule="After a sign flip, re-read the level using its new sign before trading it.",
         avoid="Do not keep trading a node by its old sign."),
    dict(id="pdhpdl", level=4, title="Previous Day High and Low", color=C_PDH,
         simple="Yesterday's high and low are levels many traders watch. Price often reacts there by rejecting, breaking through, or coming back to retest.",
         rule="A close through the level followed by a hold on the retest is a good follow trade; a quick rejection with a fresh level is a good fade.",
         avoid="Do not fade the level after it has been tapped three or more times."),
    dict(id="orb", level=4, title="Opening Range Break", color=C_NEU,
         simple="The opening range is the high and low from 9:30 to 10:00. When price closes beyond it, that often sets the direction for the morning.",
         rule="Follow a close beyond the range when it lines up with the GEX regime or a key level.",
         avoid="Do not chase a break that runs straight into a major node or the previous day high or low."),
    dict(id="midpoint", level=5, title="Midpoint Trap", color=C_NEU,
         simple="The middle between two levels has no structure to lean on. Stops are far away and targets are close, so reward versus risk is poor.",
         rule="Wait for price to reach a level instead of trading in the middle.",
         avoid="Do not open new trades at the midpoint of the previous day's range or between nodes."),
    dict(id="charm", level=5, title="Charm and Late-Day Drift", color=C_NEU,
         simple="As expiry approaches, option deltas decay and hedging flows change. After about 3pm, price often drifts toward the biggest nearby node.",
         rule="After 15:00 favor trades toward the large node and take profits early.",
         avoid="Do not start fresh swing-style trades after 15:30."),
    dict(id="aplus", level=5, title="A+ Setup", color=C_POS,
         simple="An A+ setup needs three things at once: price at a key location, a fresh strong node there, and at least 3 units of reward for every 1 of risk.",
         rule="Take A+ setups at full planned size; take setups missing one of the three at reduced size.",
         avoid="Do not force a trade when one of the three ingredients is missing."),
]
CONCEPT_IDS = {c["id"] for c in CONCEPTS}


# ---------- small helpers ----------
def hm(sec):
    return et(sec * 1000).strftime("%H:%M")


def etmin(sec):
    x = et(sec * 1000)
    return x.hour * 60 + x.minute


def fg(x):
    a = abs(x)
    s = f"{a / 1e9:.1f}B" if a >= 1e9 else f"{a / 1e6:.0f}M" if a >= 1e6 else f"{a:.0f}"
    return ("-" if x < 0 else "+") + s


def clean_flip(f):
    return None if f is None or f <= FLIP_MIN else f


def tier_of(kind):
    return 1 if kind in TIER1_KINDS or kind.startswith("FLIP_CROSS") else 2


def atr14(bars, n=14):
    """Mean true range of the last n bars of `bars` ((sec,o,h,l,c,...)); caller passes only bars known at entry."""
    if len(bars) < 3:
        return None
    seg = bars[-(n + 1):]
    trs = []
    for j, b in enumerate(seg):
        if j == 0 and len(bars) > n:
            continue  # need a prior close for TR; first element only serves as prev close
        pc = seg[j - 1][4] if j > 0 else None
        trs.append(max(b[2] - b[3], abs(b[2] - pc), abs(b[3] - pc)) if pc is not None else b[2] - b[3])
    return sum(trs) / len(trs)


def sgn(x):
    return (x > 0) - (x < 0)


class Fwd:
    """Forward-looking lookups over RTH 1m bars (t seconds = bar start)."""

    def __init__(self, rows):
        self.t = [r[0] // 1000 for r in rows]
        self.c = [r[1] for r in rows]
        self.h = [r[2] for r in rows]
        self.l = [r[3] for r in rows]

    def after(self, sec, minutes):
        """close of last bar completing by sec+minutes*60, or None if no bar starts at/after sec."""
        i0 = bisect_left(self.t, sec)
        if i0 >= len(self.t):
            return None
        i = max(min(bisect_right(self.t, sec + minutes * 60 - 60) - 1, len(self.t) - 1), i0)
        return self.c[i]

    def outcome(self, te, side_dir, entry, stop, target, risk=None):
        """te = entry bar CLOSE time, so the first 1m bar scanned starts at/after it, i.e. strictly after the entry bar."""
        risk = risk or abs(entry - stop) or 1e-9
        i0 = bisect_left(self.t, te)
        if i0 >= len(self.t):
            return None
        f15, f30 = self.after(te, 15), self.after(te, 30)
        end = te + 3600
        res, mfe, mae, last_c = "FLAT", 0.0, 0.0, entry
        i = i0
        while i < len(self.t) and self.t[i] < end:
            fav = (self.h[i] - entry) if side_dir > 0 else (entry - self.l[i])
            adv = (self.l[i] - entry) if side_dir > 0 else (entry - self.h[i])
            mfe, mae = max(mfe, fav), min(mae, adv)
            if res == "FLAT":
                hit_t = (self.h[i] >= target) if side_dir > 0 else (self.l[i] <= target)
                hit_s = (self.l[i] <= stop) if side_dir > 0 else (self.h[i] >= stop)
                if hit_s:
                    res = "LOSS"  # stop wins ties inside one bar (conservative)
                elif hit_t:
                    res = "WIN"
            last_c = self.c[i]
            i += 1
        r = -1.0 if res == "LOSS" else 2.0 if res == "WIN" else (last_c - entry) * side_dir / risk
        return dict(r=round(r, 3), mfe_r=round(mfe / risk, 3), mae_r=round(mae / risk, 3), fwd15=round((f15 - entry) * side_dir, 2), fwd30=round((f30 - entry) * side_dir, 2),
                    mfe=round(mfe, 2), mae=round(mae, 2), result=res)


# ---------- GEX helpers ----------
def snap_net(s):
    return sum(g for _, g in s["lv"]) if s["lv"] else None


def snap_king(s):
    return max(s["lv"], key=lambda x: abs(x[1]))[0] if s["lv"] else None


def gex_callouts(snaps):
    """Callouts from consecutive GEX snapshots. snaps: dicts t,spot,cw,pw,flip,lv([[strike,gex]])."""
    out = []

    def add(s, kind, concept, sev, title, text, strike, d):
        out.append(dict(t=s["t"], kind=kind, concept=concept, severity=sev, title=title, text=text,
                        price=s["spot"], strike=strike, _dir=d))

    for a, b in zip(snaps, snaps[1:]):
        sp, fl = b["spot"], clean_flip(b["flip"])
        a = dict(a, flip=clean_flip(a["flip"]))
        if fl and a["spot"] and sp:
            if a["spot"] <= fl < sp:
                add(b, "FLIP_CROSS_UP", "flip", "go", "Reclaimed gamma flip",
                    f"SPY moved above the flip at {fl:.2f} (now {sp:.2f}). Reclaiming the flip usually calms moves and favors dip buys.", fl, 1)
            elif a["spot"] >= fl > sp:
                add(b, "FLIP_CROSS_DOWN", "flip", "warn", "Lost gamma flip",
                    f"SPY slipped below the flip at {fl:.2f} (now {sp:.2f}). Below it, moves can speed up, so cut size and avoid catching falls.", fl, -1)
        if fl and a["flip"] and abs(fl - a["flip"]) >= 1.0:
            add(b, "FLIP_MIGRATE", "flip", "info", "Flip level moved",
                f"The flip moved from {a['flip']:.2f} to {fl:.2f} ({fl - a['flip']:+.2f}). The calm/fast boundary shifted {'up' if fl > a['flip'] else 'down'}.", fl, 0)
        for key, kind, nm in (("cw", "CALL_WALL_ROLL", "Call wall"), ("pw", "PUT_WALL_ROLL", "Put wall")):
            if a[key] and b[key] and a[key] != b[key]:
                up = b[key] > a[key]
                add(b, kind, "rolling", "warn", f"{nm} rolled {'up' if up else 'down'}",
                    f"{nm} stepped from {a[key]:.2f} to {b[key]:.2f}. A wall that is rolling means trend pressure; do not fade it, trail behind it.", b[key], 1 if up else -1)
        pa, pb = dict(a["lv"]), dict(b["lv"])
        for k in sorted(set(pa) & set(pb)):
            x, y = pa[k], pb[k]
            if x and y and (x > 0) != (y > 0):
                add(b, "NODE_SIGN_FLIP", "sign", "warn", f"Node {k:g} flipped sign",
                    f"The {k:g} strike changed from {fg(x)} to {fg(y)} GEX. Its old support/resistance role may reverse; re-read it before trading.", k, 0)
            elif x and y:
                r = abs(y) / abs(x) - 1
                if r >= 0.5:
                    add(b, "NODE_SURGE", "lifecycle", "info", f"Node {k:g} growing",
                        f"The {k:g} node grew {r * 100:.0f}% ({fg(x)} to {fg(y)}). Growing nodes show fresh positioning.", k, 0)
                elif r <= -0.5:
                    add(b, "NODE_FADE", "lifecycle", "info", f"Node {k:g} fading",
                        f"The {k:g} node shrank {abs(r) * 100:.0f}% ({fg(x)} to {fg(y)}). Shrinking nodes mean hedges are being unwound, so expect weaker pins.", k, 0)
        if a["lv"] and b["lv"]:
            ka, kb = snap_king(a), snap_king(b)
            if ka != kb:
                add(b, "KING_CHANGE", "king", "warn", f"King node moved to {kb:g}",
                    f"The largest node changed from {ka:g} to {kb:g}. Price now gets pulled toward {kb:g}, so adjust targets around it.", kb, 0)
            na, nb = snap_net(a), snap_net(b)
            if na and nb and (na > 0) != (nb > 0):
                add(b, "REGIME_SHIFT", "regime", "warn", "Regime shift " + ("to positive" if nb > 0 else "to negative") + " gamma",
                    f"Net top-5 GEX went from {fg(na)} to {fg(nb)}. Expect {'calmer, mean-reverting' if nb > 0 else 'faster, trending'} price action.", None, 0)
            near_a = any(abs(k - a["spot"]) <= 1.0 for k, _ in a["lv"]) if a["spot"] else True
            near_b = any(abs(k - sp) <= 1.0 for k, _ in b["lv"]) if sp else True
            if near_a and not near_b:
                below = [k for k, _ in b["lv"] if k < sp]
                above = [k for k, _ in b["lv"] if k > sp]
                lo, hi = (max(below) if below else None), (min(above) if above else None)
                span = f"between {lo:g} and {hi:g}" if lo and hi else "away from every top-5 node"
                add(b, "AIR_POCKET", "airpocket", "warn", "Entered an air pocket",
                    f"SPY at {sp:.2f} has no top-5 node within 1.00 point ({span}). Price can travel fast here; wait for the next node.", None, 0)
    return out


# ---------- per-day analysis ----------
def regime_of(snaps):
    ns = [(s["spot"], s["flip"], snap_net(s)) for s in snaps if s["spot"]]
    if not ns:
        return "UNKNOWN"
    fl = [1 if sp > f else 0 for sp, f, _ in ns if f]
    nets = [n for _, _, n in ns if n is not None]
    share = sum(fl) / len(fl) if fl else None
    netpos = sum(1 for n in nets if n > 0) / len(nets) if nets else None
    if share is None and netpos is None:
        return "UNKNOWN"
    s = share if share is not None else netpos
    n = netpos if netpos is not None else share
    if s >= 0.6 and n >= 0.5:
        return "POS_GAMMA"
    if s <= 0.4 and n <= 0.5:
        return "NEG_GAMMA"
    return "MIXED"


def zigzag_reversals(closes, thr):
    if len(closes) < 2:
        return 0
    direction, ext, rev = 0, closes[0], 0
    for c in closes[1:]:
        if direction >= 0 and c > ext:
            ext = c
            direction = direction or 1
        elif direction <= 0 and c < ext:
            ext = c
            direction = direction or -1
        elif direction > 0 and ext - c >= thr:
            direction, ext, rev = -1, c, rev + 1
        elif direction < 0 and c - ext >= thr:
            direction, ext, rev = 1, c, rev + 1
    return rev


def classify_day(rb):
    o, c = rb[0][1], rb[-1][4]
    hi, lo = max(b[2] for b in rb), min(b[3] for b in rb)
    rng = (hi - lo) or 1e-9
    eff = abs(c - o) / rng
    rev = zigzag_reversals([b[4] for b in rb], 0.3 * rng)
    if eff >= 0.5 and rev <= 2:
        dt = "TREND_UP" if c > o else "TREND_DOWN"
    elif rev >= 3 and eff < 0.4:
        dt = "WHIPSAW"
    elif eff < 0.4:
        dt = "RANGE"
    else:
        dt = ("TREND_UP" if c > o else "TREND_DOWN") if rev <= 2 else "WHIPSAW"
    return dt, eff, rev


def build_day(d, bars3, f1, lv, snaps):
    """bars3: [(sec,o,h,l,c,v,rth)], f1: Fwd, lv: dict pdh/pdl/pdc or {}, snaps: gex snapshot dicts."""
    rb = [b for b in bars3 if b[6]]
    if not rb:
        return None
    o, c = rb[0][1], rb[-1][4]
    hi, lo = max(b[2] for b in rb), min(b[3] for b in rb)
    regime = regime_of(snaps)
    dtype, eff, rev = classify_day(rb)
    snap_ts = [s["t"] for s in snaps]

    def snap_at(sec):
        i = bisect_right(snap_ts, sec) - 1
        return snaps[i] if i >= 0 else None

    pdh, pdl = lv.get("pdh"), lv.get("pdl")
    or_bars = [b for b in rb if etmin(b[0]) < 600]
    or_hi = max((b[2] for b in or_bars), default=None)
    or_lo = min((b[3] for b in or_bars), default=None)
    mid_pd = (pdh + pdl) / 2 if pdh and pdl else None

    callouts = gex_callouts(snaps)
    dyn, dco = compute_dyn(snaps, rb)
    callouts += dco
    state = {}
    events = []  # for setups
    or_done = set()
    late_done = False

    def co(t, kind, concept, sev, title, text, price, strike, d):
        callouts.append(dict(t=t, kind=kind, concept=concept, severity=sev, title=title, text=text,
                             price=round(price, 2), strike=strike, _dir=d))

    for i in range(1, len(rb)):
        b, p = rb[i], rb[i - 1]
        tc = b[0] + 180
        close, pc = b[4], p[4]
        levels = {}
        if pdh: levels["PDH"] = pdh
        if pdl: levels["PDL"] = pdl
        if mid_pd: levels["MID"] = mid_pd
        if or_hi and etmin(b[0]) >= 600:
            levels["OR_HI"], levels["OR_LO"] = or_hi, or_lo
        sn = snap_at(tc)
        if sn:
            if sn["cw"]: levels["CALL_WALL"] = sn["cw"]
            if sn["pw"]: levels["PUT_WALL"] = sn["pw"]
            if sn["flip"]: levels["FLIP"] = sn["flip"]
            if sn["lv"]: levels["KING"] = snap_king(sn)
        if not late_done and etmin(b[0]) >= 900:
            late_done = True
            co(tc, "LATE_DAY", "charm", "info", "Late-day drift window",
               f"It is {hm(tc)} ET with SPY at {close:.2f}. After 15:00 price tends to drift toward large nearby levels; keep targets short and avoid new swings after 15:30.", close, None, 0)
        for name, L in levels.items():
            st = state.get(name)
            if st is None or abs(st["val"] - L) > 0.05:
                st = state[name] = dict(val=L, taps=0, broken=0, touching=False)
            tol = 0.0003 * L
            touching = b[3] - tol <= L <= b[2] + tol
            cross = (pc > L) != (close > L)
            ev = None
            if cross or (touching and not st["touching"]):
                st["taps"] += 1
                if cross:
                    d_ = 1 if close > L else -1
                    ev = ("cross", d_)
                    st["broken"] = d_
                else:
                    d_ = sgn(close - L) or 1
                    ev = ("retest" if st["broken"] == d_ else "reject", d_)
            st["touching"] = touching
            if not ev:
                continue
            typ, d_ = ev
            taps = st["taps"]
            events.append(dict(tc=tc, name=name, L=L, typ=typ, dir=d_, taps=taps, close=close, snap=sn))
            side_word = "above" if d_ > 0 else "below"
            if name in ("PDH", "PDL"):
                lab = name
                if typ == "cross":
                    kind = f"{name}_BREAK_{'UP' if d_ > 0 else 'DOWN'}"
                    sev = "warn" if (name == "PDH" and d_ < 0) else "go"
                    co(tc, kind, "pdhpdl", sev, f"{lab} {L:.2f} closed {side_word}",
                       f"A 3m bar closed {side_word} {lab} {L:.2f} at {close:.2f} ({hm(tc)}). "
                       + ("Hold on a retest would confirm the break." if sev == "go" else "A move back under the high after a break often means a failed breakout; do not chase."),
                       close, L, d_)
                elif typ == "retest":
                    co(tc, f"{name}_RETEST", "pdhpdl", "go", f"{lab} retest holds",
                       f"Price came back to {lab} {L:.2f} and closed {side_word} it at {close:.2f}. A held retest of a broken level is a classic follow entry (tap {taps}).",
                       close, L, d_)
                else:
                    sev = "go" if taps <= 2 else "avoid"
                    co(tc, f"{name}_REJECT", "pdhpdl", sev, f"{lab} {L:.2f} rejected",
                       f"Price tested {lab} {L:.2f} and closed {side_word} it at {close:.2f} (tap {taps}). "
                       + ("Early taps are the strongest, so fading the reaction is reasonable." if taps <= 2 else "This is a late tap, so the level is likely spent; skip fading it."),
                       close, L, d_)
            elif name == "OR_HI" or name == "OR_LO":
                if typ == "cross" and ((name == "OR_HI" and d_ > 0) or (name == "OR_LO" and d_ < 0)) and name not in or_done:
                    or_done.add(name)
                    co(tc, "OR_BREAK", "orb", "go", f"Opening range broke {'up' if d_ > 0 else 'down'}",
                       f"At {hm(tc)} SPY closed {'above' if d_ > 0 else 'below'} the 9:30-10:00 range ({or_lo:.2f}-{or_hi:.2f}) at {close:.2f}. The break often sets the morning direction.",
                       close, L, d_)
            elif name in ("CALL_WALL", "PUT_WALL"):
                nm = "Call wall" if name == "CALL_WALL" else "Put wall"
                at_res = name == "CALL_WALL"
                if typ == "cross" and ((at_res and d_ > 0) or (not at_res and d_ < 0)):
                    co(tc, "WALL_TEST_BREAK", "walls", "warn", f"{nm} {L:g} broke",
                       f"SPY closed {side_word} the {nm.lower()} {L:.2f} at {close:.2f}. A close through a wall means it is not holding; do not keep fading it.", close, L, d_)
                elif typ != "cross" and ((at_res and d_ < 0) or (not at_res and d_ > 0)):
                    co(tc, "WALL_TEST_HOLD", "walls", "go" if taps <= 2 else "avoid", f"{nm} {L:g} held",
                       f"SPY tested the {nm.lower()} {L:.2f} and held at {close:.2f} (tap {taps}). "
                       + ("A fresh wall gives a clean fade with a stop just beyond it." if taps <= 2 else "Repeated taps wear a wall out; be careful fading it again."), close, L, d_)
            elif name == "FLIP" and typ != "cross":
                co(tc, "FLIP_HOLD" if typ == "retest" else "FLIP_REJECT", "flip", "go" if taps <= 2 else "avoid",
                   f"Flip {L:.2f} acting as {'support' if d_ > 0 else 'resistance'}",
                   f"SPY touched the gamma flip {L:.2f} and closed {side_word} it at {close:.2f} (tap {taps}). "
                   "The flip often behaves like support or resistance; a clean close back through it cancels the idea.", close, L, d_)
            elif name == "MID" and typ == "cross":
                co(tc, "MIDPOINT", "midpoint", "avoid", "Middle of yesterday's range",
                   f"SPY crossed the midpoint {L:.2f} between PDH {pdh:.2f} and PDL {pdl:.2f}. There is no level to lean on here, so reward-to-risk is poor; wait for an edge.", close, L, 0)
            if taps >= 3 and name != "MID":
                co(tc, "THIRD_TAP", "taps", "avoid", f"Tap {taps} on {name.replace('_', ' ').title()} {L:.2f}",
                   f"{name.replace('_', ' ').title()} {L:.2f} has now been touched {taps} times ({hm(tc)}). Later taps are weaker, so avoid fading it.", close, L, 0)

    # dedupe: same kind+strike within 9 min only once
    callouts.sort(key=lambda x: x["t"])
    last, kept = {}, []
    for x in callouts:
        key = (x["kind"], None if x["strike"] is None else round(x["strike"], 2))
        if key in last and x["t"] - last[key] < DEDUPE_S:
            continue
        last[key] = x["t"]
        f30 = f1.after(x["t"], 30)
        x["tier"] = tier_of(x["kind"])
        x["_fwd30"] = None if f30 is None or x["price"] is None else f30 - x["price"]
        kept.append(x)
    kept_all = kept
    legacy = [x for x in kept if x["kind"] not in DYN_KINDS]
    if len(legacy) > CAP:  # cap applies to the pre-existing kinds exactly as before; dynamics kinds get their own budget
        pri = sorted(legacy, key=lambda x: (SEV_RANK[x["severity"]], x["t"]))[:CAP]
        legacy = sorted(pri, key=lambda x: x["t"])
    callouts_out = sorted(legacy + [x for x in kept if x["kind"] in DYN_KINDS][:DYN_CAP], key=lambda x: x["t"])

    # setups
    setups, seen = [], {}
    for e in events:
        if e["tc"] < rb[0][0] + 300:
            continue
        d_, name, L = e["dir"], e["name"], e["L"]
        key = (name, d_)
        if key in seen and e["tc"] - seen[key] < 900:
            continue
        entry = e["close"]
        buf = 0.001 * entry
        stop = L - d_ * buf
        if (entry - stop) * d_ <= 0:
            continue
        struct_risk = abs(entry - stop)
        atr = atr14([b for b in rb if b[0] + 180 <= e["tc"]])  # only bars closed by entry: no lookahead
        risk = max(struct_risk, atr or 0.0)
        stop = entry - d_ * risk
        cands = [v for n_, v in e_levels(e, pdh, pdl, or_hi, or_lo, e["snap"], e["tc"]) if n_ != name and (v - entry) * d_ >= 0.0002 * entry]
        assumed = not cands
        nxt = (min(cands, key=lambda v: abs(v - entry)) if cands else entry + d_ * 3 * risk)
        rr = abs(nxt - entry) / risk  # reward to next level, used only for grading
        target = entry + d_ * 2 * risk
        oc = f1.outcome(e["tc"], d_, entry, stop, target, risk)
        if oc is None:
            continue
        seen[key] = e["tc"]
        fade = e["typ"] == "reject"
        sn = e["snap"]
        net = snap_net(sn) if sn else None
        reg = ("POS_GAMMA" if net > 0 else "NEG_GAMMA") if net is not None else regime
        keynames = {"PDH": pdh, "PDL": pdl, "CALL_WALL": sn and sn["cw"], "PUT_WALL": sn and sn["pw"],
                    "FLIP": sn and sn["flip"], "KING": sn and sn["lv"] and snap_king(sn)}
        near = [(n_, v) for n_, v in keynames.items() if v and abs(entry - v) / entry <= 0.0015]
        nonmid = name != "MID"
        for m in ([mid_pd] if mid_pd else []) + ([(sn["cw"] + sn["pw"]) / 2] if sn and sn["cw"] and sn["pw"] else []):
            if abs(entry - m) / entry <= 0.0005:
                nonmid = False
        late_ok = e["tc"] <= (et(rb[0][0] * 1000).replace(hour=15, minute=30, second=0).timestamp())
        if reg in ("POS_GAMMA", "NEG_GAMMA"):
            reg_ok = fade == (reg == "POS_GAMMA")
            reg_note = f"{reg.replace('_', ' ').title()}: {'fade' if reg == 'POS_GAMMA' else 'follow'} favored, this is a {'fade' if fade else 'follow'}"
            reg_pts = 20 if reg_ok else 0
        else:
            reg_ok, reg_pts = False, 10
            reg_note = "No GEX data for this time, regime unknown (half credit)"
        known = [b for b in rb if b[0] < e["tc"]]  # no lookahead: only bars closed before entry
        dtype_now = classify_day(known)[0] if len(known) >= 10 else "EARLY"
        if dtype_now == "TREND_UP": trend_ok = d_ > 0
        elif dtype_now == "TREND_DOWN": trend_ok = d_ < 0
        elif dtype_now == "RANGE": trend_ok = fade
        else: trend_ok = False
        fresh = e["taps"] <= 2
        factors = [
            dict(name="At key level", ok=bool(near), note=(f"{near[0][0]} {near[0][1]:.2f} is {abs(entry - near[0][1]):.2f} pts away" if near else f"{name.replace('_', ' ')} {L:.2f} is not a PDH/PDL/wall/king/flip level")),
            dict(name="Regime agrees", ok=reg_ok, note=reg_note),
            dict(name="Fresh level (tap 1-2)", ok=fresh, note=f"Tap {e['taps']} of {name.replace('_', ' ')} {L:.2f}"),
            dict(name="R:R >= 3", ok=rr >= 3, note=f"Risk {risk:.2f}, reward {abs(target - entry):.2f} ({rr:.1f}:1)" + (" with no next level, 3x risk assumed" if assumed else f" to next level {nxt:.2f}")),
            dict(name="Not at midpoint", ok=nonmid, note="Away from range midpoint" if nonmid else "At a midpoint with no structure"),
            dict(name="Before 15:30", ok=late_ok, note=f"Entry at {hm(e['tc'])} ET"),
            dict(name="Trend so far agrees", ok=trend_ok, note=f"Day so far {dtype_now.replace('_', ' ').lower()}, trade is a {'fade' if fade else 'follow'} {'long' if d_ > 0 else 'short'}"),
        ]
        score = (20 if near else 0) + reg_pts + (15 if fresh else 0) + round(20 * min(rr / 3, 1)) + (10 if nonmid else 0) + (5 if late_ok else 0) + (10 if trend_ok else 0)
        hard = e["taps"] >= 3 or not nonmid or rr < 1.5
        grade = "AVOID" if hard or score < 40 else "A" if score >= 80 else "B" if score >= 60 else "C"
        setups.append(dict(t=e["tc"], side="LONG" if d_ > 0 else "SHORT", grade=grade, score=int(score), factors=factors,
                           entry=round(entry, 2), stop=round(stop, 2), target=round(target, 2), outcome=oc,
                           r=oc["r"], mfe_r=oc["mfe_r"], mae_r=oc["mae_r"], risk=round(risk, 2),
                           kind=f"{name}:{e['typ'].upper()}", _day=d,
                           _fade=fade, _taps=e["taps"], _name=name))

    # summary text
    chg = c - o
    nbreak = sum(1 for x in kept_all if x["kind"].startswith(("PDH_BREAK", "PDL_BREAK")))
    orb = next((x for x in kept_all if x["kind"] == "OR_BREAK"), None)
    dnames = dict(TREND_UP="trend-up", TREND_DOWN="trend-down", RANGE="range-bound", WHIPSAW="whipsaw")
    title = f"{dnames[dtype].capitalize()} day: SPY {chg / o * 100:+.2f}% ({chg:+.2f} pts), range {hi - lo:.2f}"
    close_pos = (c - lo) / (hi - lo) * 100 if hi > lo else 50
    play = {
        "TREND_UP": f"Trend concept: price closed at {close_pos:.0f}% of the day's range after {rev} reversal(s); following breaks of PDH/opening range beat fading.",
        "TREND_DOWN": f"Trend concept: price closed at {close_pos:.0f}% of the day's range after {rev} reversal(s); following breaks of PDL/opening range beat fading.",
        "RANGE": f"Range concept: only {abs(chg):.2f} pts of the {hi - lo:.2f} pt range held at the close, so fading edges and avoiding midpoints worked best.",
        "WHIPSAW": f"Whipsaw concept: {rev} swings of at least {0.3 * (hi - lo):.2f} pts with a small net move ({chg:+.2f}); fade only extremes or sit out.",
    }[dtype]
    if orb:
        play += f" Opening range broke {'up' if orb['_dir'] > 0 else 'down'} at {hm(orb['t'])}."
    if nbreak:
        play += f" {nbreak} PDH/PDL break(s) logged."
    if regime != "UNKNOWN":
        play += f" Regime {regime.replace('_', ' ').lower()}."
    summary = dict(open=round(o, 2), close=round(c, 2), chg_pct=round(chg / o * 100, 2), hi=round(hi, 2), lo=round(lo, 2),
                   regime=regime, day_type=dtype, title=title, playbook=play, has_gex=bool(snaps))

    # chapters
    phases = [("Open", 570, 600), ("Morning", 600, 690), ("Midday", 690, 840), ("Afternoon", 840, 930), ("Close", 930, 960)]
    chapters = []
    for ph, a, z in phases:
        pb = [b for b in rb if a <= etmin(b[0]) < z]
        if not pb:
            continue
        po, pcl = pb[0][1], pb[-1][4]
        phi, plo = max(b[2] for b in pb), min(b[3] for b in pb)
        t0, t1 = pb[0][0], pb[-1][0] + 180
        cs = sorted([x for x in callouts_out if t0 <= x["t"] < t1], key=lambda x: (SEV_RANK[x["severity"]], x["t"]))[:2]
        mv = pcl - po
        word = "rose" if mv > 0.05 else "fell" if mv < -0.05 else "was flat"
        txt = f"From {hm(t0)} to {hm(t1)} ET SPY {word} from {po:.2f} to {pcl:.2f} ({mv:+.2f} pts) in a {phi - plo:.2f} pt range ({plo:.2f}-{phi:.2f})."
        if cs:
            txt += " Key moments: " + "; ".join(f"{hm(x['t'])} {x['title']}" for x in sorted(cs, key=lambda x: x["t"])) + "."
        else:
            txt += " No notable level events."
        chapters.append(dict(t0=t0, t1=t1, phase=ph, title=f"{ph}: {word} {abs(mv):.2f} pts" if word != "was flat" else f"{ph}: flat", text=txt))
    sr = study_sr(rb, snap_at) if snaps else []
    return dict(summary=summary, callouts=callouts_out, chapters=chapters, setups=setups, dyn=dyn, sr=sr), kept_all


def e_levels(e, pdh, pdl, or_hi, or_lo, sn, tc):
    out = []
    if pdh: out.append(("PDH", pdh))
    if pdl: out.append(("PDL", pdl))
    if or_hi and etmin(tc - 180) >= 600:
        out += [("OR_HI", or_hi), ("OR_LO", or_lo)]
    if sn:
        for n_, k in (("CALL_WALL", "cw"), ("PUT_WALL", "pw"), ("FLIP", "flip")):
            if sn[k]: out.append((n_, sn[k]))
        if sn["lv"]: out.append(("KING", snap_king(sn)))
    return out


# ---------- stats ----------
CHOP_KINDS = ("THIRD_TAP", "MIDPOINT")


def boot_ci(by_day):
    """95% CI of pooled mean R, resampling whole days. by_day: {day: [r,...]}. Deterministic (seeded)."""
    days = sorted(by_day)
    if not days:
        return None, None
    rng = random.Random(BOOT_SEED)
    means = []
    for _ in range(BOOT_N):
        pool = [r for d in (rng.choice(days) for _ in days) for r in by_day[d]]
        means.append(sum(pool) / len(pool))
    means.sort()
    return means[int(0.025 * BOOT_N)], means[int(0.975 * BOOT_N) - 1]


def r_stats(ss):
    rs = [s["r"] for s in ss]
    n = len(rs)
    if not n:
        return dict(n=0, days=0, win=0.0, mean_r=None, median_r=None, ci_lo=None, ci_hi=None, verdict="AMBER", unproven=True)
    by_day = {}
    for s in ss:
        by_day.setdefault(s["_day"], []).append(s["r"])
    lo, hi = boot_ci(by_day)
    srt = sorted(rs)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    verdict = "GREEN" if lo > 0 and n >= MIN_N else "RED" if hi < 0 else "AMBER"
    return dict(n=n, days=len(by_day), win=round(sum(s["outcome"]["result"] == "WIN" for s in ss) / n, 3), mean_r=round(sum(rs) / n, 3),
                median_r=round(med, 3), ci_lo=round(lo, 3), ci_hi=round(hi, 3), verdict=verdict, unproven=n < MIN_N)


SR_LOOK = 5      # 3m bars (15 min) to judge a touch
SR_GAP = 900     # one touch per level per 15 min


def study_sr(rb, snap_at):
    """Support/resistance study. A touch is a 3m bar whose range reaches a GEX level while the previous
    close was on one side. held = no 3m close beyond the level (by > tol) in the next 15 min; bounce =
    best move away from the level in that window. Levels: flip, call/put wall, king, other top-5 nodes."""
    out, last = [], {}
    for i in range(1, len(rb) - 1):
        b, pc = rb[i], rb[i - 1][4]
        sn = snap_at(b[0] + 180)
        if not sn:
            continue
        lv = []
        if sn["flip"]: lv.append(("FLIP", sn["flip"], 0))
        if sn["cw"]: lv.append(("CALL_WALL", sn["cw"], 0))
        if sn["pw"]: lv.append(("PUT_WALL", sn["pw"], 0))
        king = snap_king(sn) if sn["lv"] else None
        for k, g in (sn["lv"] or []):
            nm = "KING" if k == king else ("NODE_POS" if g > 0 else "NODE_NEG")
            lv.append((nm, k, g))
        gl = {round(x[1]) for x in lv}
        lv += [("BASELINE", float(k), 0) for k in range(int(b[3]), int(b[2]) + 2) if k not in gl]
        for name, L, g in lv:
            tol = 0.0003 * L
            if not (b[3] - tol <= L <= b[2] + tol) or abs(pc - L) <= tol:
                continue
            key = (name, round(L, 2))
            if key in last and b[0] - last[key] < SR_GAP:
                continue
            last[key] = b[0]
            side = 1 if pc > L else -1  # 1 = level below price (support test), -1 = resistance test
            win = rb[i:i + 1 + SR_LOOK]
            broke = any((x[4] - L) * side < -tol for x in win)
            bounce = max((x[2] - L) if side > 0 else (L - x[3]) for x in win)
            out.append(dict(t=b[0] + 180, name=name, L=round(L, 2), role="support" if side > 0 else "resistance",
                            sign=(1 if g > 0 else -1 if g < 0 else 0), held=not broke, bounce=round(max(bounce, 0), 2)))
    return out


def build_sr_stats(by_day):
    rows = [dict(x, day=d) for d, xs in by_day.items() for x in (xs or [])]
    res = {}
    for name in ("FLIP", "CALL_WALL", "PUT_WALL", "KING", "NODE_POS", "NODE_NEG", "BASELINE"):
        xs = [x for x in rows if x["name"] == name]
        if not xs:
            continue
        held = [x for x in xs if x["held"]]
        bnc = sorted(x["bounce"] for x in held)
        res[name] = dict(n=len(xs), days=len({x["day"] for x in xs}), held_pct=round(100 * len(held) / len(xs), 1),
                         support_held=_pct([x for x in xs if x["role"] == "support"]),
                         resistance_held=_pct([x for x in xs if x["role"] == "resistance"]),
                         median_bounce=bnc[len(bnc) // 2] if bnc else None, unproven=len(xs) < 30)
    return res


def _pct(xs):
    return dict(n=len(xs), held_pct=round(100 * sum(x["held"] for x in xs) / len(xs), 1) if xs else None)


def build_stats(all_callouts, all_setups):
    kinds = {}
    for x in all_callouts:
        f = x.get("_fwd30")
        if f is None:
            continue
        if x["_dir"] != 0:
            kinds.setdefault(x["kind"], []).append((f * x["_dir"] > 0, f * x["_dir"]))
        elif x["kind"] in CHOP_KINDS:
            kinds.setdefault(x["kind"], []).append((abs(f) < 0.001 * x["price"], abs(f)))
    by_kind = [dict(kind=k, n=len(v), hit=round(sum(h for h, _ in v) / len(v), 3), avg_fwd30=round(sum(p for _, p in v) / len(v), 2))
               for k, v in sorted(kinds.items())]
    for k in sorted({s["kind"] for s in all_setups}):
        by_kind.append(dict(kind=k, src="setup", **r_stats([s for s in all_setups if s["kind"] == k])))
    by_grade = []
    for g in ("A", "B", "C", "AVOID"):
        ss = [s for s in all_setups if s["grade"] == g]
        n = len(ss)
        st = r_stats(ss)
        by_grade.append(dict(grade=g, avg_pts=round(sum(s["outcome"]["fwd30"] for s in ss) / n, 2) if n else 0.0, **st))
    keep, avoid = [], []
    low = lambda n: " (low sample)" if n < 5 else ""
    for r in sorted((r for r in by_kind if r.get("src") != "setup"), key=lambda r: -r["n"]):
        if r["kind"] in CHOP_KINDS:
            line = f"{r['kind']} was followed by chop (30m move under 0.1%) {r['hit'] * 100:.0f}% of {r['n']} times{low(r['n'])}."
            if r["hit"] >= 0.5:
                avoid.append(line + " Skip trades here.")
        elif r["hit"] >= 0.6 and r["avg_fwd30"] >= 0.25 and r["n"] >= 5:  # needs edge in size too, not just direction
            keep.append(f"{r['kind']}: price went the expected way {r['hit'] * 100:.0f}% of {r['n']} times, avg {r['avg_fwd30']:+.2f} pts in 30 min{low(r['n'])}.")
        elif r["hit"] <= 0.45:
            avoid.append(f"{r['kind']}: price went the expected way only {r['hit'] * 100:.0f}% of {r['n']} times, avg {r['avg_fwd30']:+.2f} pts in 30 min{low(r['n'])}.")
    for r in by_grade:
        if not r["n"]:
            continue
        w = int(round(r["win"] * r["n"]))
        line = f"Grade {r['grade']} setups hit target before stop {w} of {r['n']} times ({r['win'] * 100:.0f}%), avg {r['avg_pts']:+.2f} pts after 30 min{low(r['n'])}."
        if r["grade"] == "AVOID":
            (keep if r["win"] <= 0.4 else avoid).append(line + (" The AVOID filter kept you out of weak trades." if r["win"] <= 0.4 else " The AVOID filter did not clearly help in this sample."))
        else:
            (keep if r["win"] >= 0.4 else avoid).append(line)
    if all_setups:
        for name in ("At key level", "Regime agrees", "Fresh level (tap 1-2)", "R:R >= 3", "Not at midpoint", "Trend so far agrees"):
            yes = [s for s in all_setups if any(f["name"] == name and f["ok"] for f in s["factors"])]
            no = [s for s in all_setups if s not in yes]
            if not yes or not no:
                continue
            wy = sum(s["outcome"]["result"] == "WIN" for s in yes) / len(yes)
            wn = sum(s["outcome"]["result"] == "WIN" for s in no) / len(no)
            txt = f"'{name}' met: {wy * 100:.0f}% wins (n={len(yes)}{low(len(yes)).replace(' (low sample)', ', low sample') if len(yes) < 5 else ''}) vs {wn * 100:.0f}% when not met (n={len(no)})."
            if wy - wn >= 0.1:
                keep.append("Prefer setups where this holds. " + txt)
            elif wy - wn <= -0.1:
                avoid.append("This factor did not help in this sample. " + txt)
    return dict(by_kind=by_kind, by_grade=by_grade, keep=keep[:10], avoid=avoid[:10])


# ---------- king-node dynamics (docs/DYNAMICS_SPEC.md) ----------
GATE_FRAC, AIR_MIN, MAGNET_MIN_DK, MAGNET_WIN_S, CAP_MIN = 0.35, 3.0, 1.5, 1800, 90
SERIES_MAX = 400


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def snap_gate(s):
    """Nearest-to-spot node strictly between spot and king with |gex| >= 0.35|king|, else None."""
    if not s["lv"] or s["spot"] is None:
        return None
    k, kg = max(s["lv"], key=lambda x: abs(x[1]))
    sp = s["spot"]
    c = [x for x, g in s["lv"] if min(sp, k) < x < max(sp, k) and abs(g) >= GATE_FRAC * abs(kg)]
    return min(c, key=lambda x: abs(x - sp)) if c else None


def air_pockets(spot, strikes):
    """Gaps >= 3.0 between adjacent points of the listed strikes plus spot (spot is a boundary)."""
    pts = sorted(set(strikes) | ({spot} if spot is not None else set()))
    return [[a, b] for a, b in zip(pts, pts[1:]) if b - a >= AIR_MIN - 1e-9]


def compute_dyn(snaps, rb):
    """King-node dynamics for one day. snaps: GEX snapshot dicts; rb: RTH 3m bars (sec,o,h,l,c,...).
    Returns (dyn, callouts). Callouts are stamped at the moment their outcome becomes known and their text
    uses only data at or before that time; later-looking fields (mins_to_next, leads_price, magnet windows)
    live only in dyn."""
    snaps = [s for s in snaps if s["lv"] and s["spot"] is not None]
    if not snaps:
        return None, []
    ts = [s["t"] for s in snaps]
    kings = [snap_king(s) for s in snaps]
    kg = [dict(s["lv"])[k] for s, k in zip(snaps, kings)]
    callouts = []

    def snap_at(sec):
        i = bisect_right(ts, sec) - 1
        return snaps[i] if i >= 0 else None

    def co(t, kind, concept, title, text, price, strike, d):
        callouts.append(dict(t=t, kind=kind, concept=concept, severity="info", title=title, text=text,
                             price=round(price, 2), strike=strike, _dir=d))

    series = [[s["t"], s["spot"], k, g, round(k - s["spot"], 2), snap_gate(s), air_pockets(s["spot"], [x for x, _ in s["lv"]])]
              for s, k, g in zip(snaps, kings, kg)]
    if len(series) > SERIES_MAX:
        series = series[::2]

    # king moves
    king_moves = []
    for i in range(1, len(snaps)):
        if kings[i] == kings[i - 1]:
            continue
        s, K, t0 = snaps[i], kings[i], snaps[i]["t"]
        j = bisect_right(ts, t0 - 1800) - 1
        tr = None
        if j >= 0:
            ch = (s["spot"] - snaps[j]["spot"]) / snaps[j]["spot"]
            tr = "FLAT" if abs(ch) < 0.0015 else "UP" if ch > 0 else "DOWN"
        lead, t_reach = None, None
        span = K - s["spot"]
        for m in range(i + 1, len(snaps)):
            if snaps[m]["t"] > t0 + 1800:
                break
            if span and (snaps[m]["spot"] - s["spot"]) / span >= 0.5:
                lead, t_reach = True, snaps[m]["t"]
                break
        if lead is None and ts[-1] >= t0 + 1800:
            lead = False
        king_moves.append(dict(t=t0, **{"from": kings[i - 1]}, to=K, dir="UP" if K > kings[i - 1] else "DOWN",
                               spot=s["spot"], trend_30m=tr, leads_price=lead))
        if lead:
            sm = snap_at(t_reach)
            co(t_reach, "KING_LEADS", "king", f"Price followed the new king {K:g}",
               f"The king moved to {K:g} at {hm(t0)} and price covered half the distance toward it by {hm(t_reach)} "
               f"({sm['spot']:.2f}, {(t_reach - t0) / 60:.0f} min). The king is acting as a magnet.",
               sm["spot"], K, sgn(span))

    # magnet windows (fixed king from the window start)
    wins, i = [], 0
    while i < len(snaps):
        dk0 = kings[i] - snaps[i]["spot"]
        if abs(dk0) < MAGNET_MIN_DK:
            i += 1
            continue
        e = bisect_left(ts, ts[i] + MAGNET_WIN_S)
        if e >= len(snaps):
            break
        dk1 = kings[i] - snaps[e]["spot"]
        wins.append(dict(t=ts[i], dk0=round(abs(dk0), 2), dk1=round(abs(dk1), 2), converged=abs(dk1) <= 0.5 * abs(dk0),
                         sign="POS" if kg[i] > 0 else "NEG"))
        i = e
    magnet = dict(n_windows=len(wins), conv_rate=round(sum(w["converged"] for w in wins) / len(wins), 3) if wins else None,
                  median_dk_start=median([w["dk0"] for w in wins]), median_dk_end=median([w["dk1"] for w in wins]), windows=wins)

    # bar-based events: breaks, pocket runs, gate tests
    def pre(b):  # snapshot known before the bar opened
        return snap_at(b[0])

    breaks, runs, gates = [], [], []
    for i in range(1, len(rb)):
        b, pc, tc = rb[i], rb[i - 1][4], rb[i][0] + 180
        sn = snap_at(tc)
        if sn:
            strikes = sorted(k for k, _ in sn["lv"])
            gex = dict(sn["lv"])
            for K in strikes:
                d = 1 if (pc <= K and b[4] >= K + 0.25) else -1 if (pc >= K and b[4] <= K - 0.25) else 0
                if not d:
                    continue
                beyond = [x for x in strikes if (x - K) * d > 0]
                nx = (min(beyond) if d > 0 else max(beyond)) if beyond else None
                mins = None
                if nx is not None:
                    for bj in rb[i:]:
                        if (bj[2] >= nx) if d > 0 else (bj[3] <= nx):
                            m = max((bj[0] + 180 - tc) / 60, 0)
                            mins = m if m <= CAP_MIN else None
                            break
                gap = abs(nx - K) if nx is not None else None
                breaks.append(dict(t=tc, strike=K, dir="UP" if d > 0 else "DOWN", sign="POS" if gex[K] > 0 else "NEG",
                                   next_strike=nx, mins_to_next=None if mins is None else round(mins, 1),
                                   pts_per_min=round(gap / mins, 3) if mins else None,
                                   through_air=bool(gap is not None and gap >= AIR_MIN - 1e-9), reached=mins is not None))
        # pocket runs: close enters a gap between listed strikes from outside it, then touches the far edge
        sp = pre(b)
        if sp:
            st = sorted(k for k, _ in sp["lv"])
            for lo, hi in zip(st, st[1:]):
                if hi - lo < AIR_MIN - 1e-9 or not lo < b[4] < hi:
                    continue
                d = 1 if pc <= lo else -1 if pc >= hi else 0
                if not d:
                    continue
                far, near = (hi, lo) if d > 0 else (lo, hi)
                for bj in rb[i + 1:]:
                    tj = bj[0] + 180
                    if tj - tc > CAP_MIN * 60 or (bj[3] <= near if d > 0 else bj[2] >= near):
                        break
                    if (bj[2] >= far) if d > 0 else (bj[3] <= far):
                        mins = (tj - tc) / 60
                        runs.append(dict(t=tc, lo=lo, hi=hi, dir="UP" if d > 0 else "DOWN", mins=round(mins, 1),
                                         pts_per_min=round((hi - lo) / mins, 3), t_exit=tj))
                        co(tj, "POCKET_RUN", "airpocket", f"Ran through air pocket {lo:g}-{hi:g}",
                           f"Price entered the air pocket {lo:g}-{hi:g} at {hm(tc)} and reached {far:g} in {mins:.0f} min "
                           f"({(hi - lo) / mins:.1f} pts/min). Little GEX in the gap means little to slow price.", bj[4], lo, d)
                        break
    # gate tests: a bar whose extreme comes within 0.3 of the gatekeeper known before it opened
    gi = 0
    next_ok = {}
    for i in range(len(rb)):
        b = rb[i]
        sn = pre(b)
        if not sn or i < gi:
            continue
        G = snap_gate(sn)
        if G is None or b[0] < next_ok.get(G, 0):
            continue
        d = 1 if G > sn["spot"] else -1
        if d * (G - (b[2] if d > 0 else b[3])) > 0.3:
            continue
        K = snap_king(sn)
        for j in range(i, len(rb)):
            bj = rb[j]
            tj = bj[0] + 180
            if tj - (rb[i][0] + 180) > CAP_MIN * 60:
                break
            if (bj[4] - G) * d >= 0.25:
                res, rev = "BREAK", 0.0
            elif (G - (bj[4] if j == i else (bj[3] if d > 0 else bj[2]))) * d >= 1.0:
                res, rev = "HOLD", (G - (bj[4] if j == i else (bj[3] if d > 0 else bj[2]))) * d
            else:
                continue
            t0 = rb[i][0] + 180
            mins = (tj - t0) / 60
            gates.append(dict(t=t0, strike=G, result=res, mins=round(mins, 1)))
            if res == "HOLD":
                co(tj, "GATEKEEPER_HOLD", "gatekeeper", f"Gatekeeper {G:g} held",
                   f"Price tested the gatekeeper {G:g} at {hm(t0)} and reversed {rev:.1f} pts within {mins:.0f} min. "
                   f"The path to the king {K:g} stays blocked for now.", bj[4], G, -d)
            else:
                co(tj, "GATEKEEPER_BREAK", "gatekeeper", f"Gatekeeper {G:g} broke",
                   f"A 3m bar closed {bj[4]:.2f}, beyond the gatekeeper {G:g} ({mins:.0f} min after the test began). "
                   f"The path to the king {K:g} is open.", bj[4], G, d)
            next_ok[G] = tj
            gi = j + 1
            break
    dyn = dict(series=series, king_moves=king_moves, magnet=magnet, breaks=breaks, pocket_runs=runs, gate_tests=gates)
    return dyn, callouts


def build_dyn_stats(dyns):
    """Pool dyn across GEX days. dyns: {day: dyn}."""
    dyns = {d: v for d, v in dyns.items() if v}
    mk = lambda items, key: dict(n=len(items), days=len({d for d, _ in items}), unproven=len(items) < MIN_N)
    kms = [(d, m) for d, v in dyns.items() for m in v["king_moves"]]
    vt = {a: {b: sum(1 for _, m in kms if m["dir"] == a and m["trend_30m"] == b) for b in ("UP", "DOWN", "FLAT")} for a in ("UP", "DOWN")}
    lp = [m["leads_price"] for _, m in kms if m["leads_price"] is not None]
    kvt = dict(counts=vt, n=len(kms), days=len({d for d, _ in kms}), leads_price_n=len(lp),
               leads_price_pct=round(100 * sum(lp) / len(lp), 1) if lp else None, unproven=len(kms) < MIN_N)
    ws = [(d, w) for d, v in dyns.items() for w in v["magnet"]["windows"]]
    rate = lambda xs: round(sum(w["converged"] for _, w in xs) / len(xs), 3) if xs else None
    mag = dict(n=len(ws), days=len({d for d, _ in ws}), conv_rate=rate(ws), unproven=len(ws) < MIN_N,
               by_regime={r: dict(n=len(x), days=len({d for d, _ in x}), conv_rate=rate(x), unproven=len(x) < MIN_N)
                          for r in ("POS", "NEG") for x in [[(d, w) for d, w in ws if w["sign"] == r]]})
    bs = [(d, b) for d, v in dyns.items() for b in v["breaks"] if b["next_strike"] is not None]
    part = lambda xs: dict(n=len(xs), days=len({d for d, _ in xs}), unproven=len(xs) < MIN_N,
                           reached_pct=round(100 * sum(b["reached"] for _, b in xs) / len(xs), 1) if xs else None,
                           median_pts_per_min=None if not [1 for _, b in xs if b["pts_per_min"] is not None] else round(median([b["pts_per_min"] for _, b in xs if b["pts_per_min"] is not None]), 3))
    air = [(d, b) for d, b in bs if b["through_air"]]
    ground = [(d, b) for d, b in bs if not b["through_air"]]
    brk = dict(n=len(bs), days=len({d for d, _ in bs}), unproven=len(bs) < MIN_N,
               reached_pct=part(bs)["reached_pct"], through_air=part(air), not_air=part(ground))
    gt = [(d, g) for d, v in dyns.items() for g in v["gate_tests"]]
    nh = sum(g["result"] == "HOLD" for _, g in gt)
    gate = dict(n=len(gt), days=len({d for d, _ in gt}), unproven=len(gt) < MIN_N,
                hold_pct=round(100 * nh / len(gt), 1) if gt else None, break_pct=round(100 * (len(gt) - nh) / len(gt), 1) if gt else None)
    return dict(king_vs_trend=kvt, magnet=mag, break_speed=brk, gate=gate)


# ---------- DB + main ----------
def load_days(con, days):
    out = {}
    for d in days:
        bars3 = con.execute("SELECT t,o,h,l,c,v,rth FROM candles_3m WHERE day=? ORDER BY t", (d,)).fetchall()
        bars3 = [(t // 1000, o, h, l, c, round(v or 0), r) for t, o, h, l, c, v, r in bars3]
        f1 = Fwd(con.execute("SELECT t,c,h,l FROM candles_1m WHERE day=? AND rth=1 ORDER BY t", (d,)).fetchall())
        r = con.execute("SELECT pdh,pdl,pdc FROM day_levels WHERE day=?", (d,)).fetchone()
        lv = dict(pdh=r[0], pdl=r[1], pdc=r[2]) if r else {}
        lvl = {}
        for ts, k, g in con.execute("SELECT ts,strike,gex FROM gex_levels WHERE day=? ORDER BY ts,rank", (d,)):
            lvl.setdefault(ts, []).append([k, g])
        snaps = [dict(t=ts // 1000, spot=sp, cw=cw, pw=pw, flip=clean_flip(fl), lv=lvl.get(ts, []))
                 for ts, sp, cw, pw, fl in con.execute("SELECT ts,spot,call_wall,put_wall,flip FROM gex_snapshots WHERE day=? ORDER BY ts", (d,))]
        out[d] = (bars3, f1, lv, snaps)
    return out


def build(db_path, out_path):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    days = [r[0] for r in con.execute("SELECT DISTINCT day FROM candles_3m WHERE day>=? ORDER BY day", (SITE_FROM,))]
    data = load_days(con, days)
    con.close()
    res, all_co, all_su, lines = {}, [], [], []
    for d in days:
        bars3, f1, lv, snaps = data[d]
        r = build_day(d, bars3, f1, lv, snaps)
        if not r:
            continue
        day, kept_all = r
        all_co += kept_all
        all_su += day["setups"]
        res[d] = dict(bars=[list(b[:6]) for b in bars3], levels=lv,
                      gex=[[s["t"], s["spot"], s["cw"], s["pw"], s["flip"], s["lv"]] for s in snaps], **day)
        gc = {g: sum(s["grade"] == g for s in day["setups"]) for g in ("A", "B", "C", "AVOID")}
        lines.append(f"{d}: callouts={len(day['callouts'])} setups={len(day['setups'])} "
                     f"A={gc['A']} B={gc['B']} C={gc['C']} AVOID={gc['AVOID']} {day['summary']['day_type']} {day['summary']['regime']}")
    stats = build_stats(all_co, all_su)
    stats["dynamics"] = build_dyn_stats({d: v.get("dyn") for d, v in res.items()})
    stats["sr"] = build_sr_stats({d: v.get("sr") for d, v in res.items()})
    for dv in res.values():
        for x in dv["callouts"]:
            x.pop("_dir", None); x.pop("_fwd30", None)
        for s in dv["setups"]:
            for k in ("_fade", "_taps", "_name", "_day"):
                s.pop(k, None)
    algo_path = Path(__file__).resolve().parent.parent / "data" / "gex_algo.json"
    if algo_path.exists():  # GEX King-Magnet algo (scripts/gex_algo.py)
        A = json.loads(algo_path.read_text())
        for d, dv in res.items():
            dv["algo"] = [dict(x, t=x["t"] // 1000, exit_t=x["exit_t"] // 1000) for x in A.get("signals", {}).get(d, [])]  # ms -> s like callouts
        stats["algo"] = {k: A.get(k) for k in ("note", "oos", "in_sample", "final_params", "random_side_perm", "folds")}
    doc = dict(symbol=SYMBOL, generated=datetime.now().astimezone().isoformat(timespec="seconds"),
               concepts=CONCEPTS, days=res, stats=stats)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, separators=(",", ":")))
    return doc, lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    doc, lines = build(a.db, a.out)
    print("\n".join(lines))
    print(f"wrote {a.out} ({Path(a.out).stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
