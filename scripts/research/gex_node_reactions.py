#!/usr/bin/env python3
"""GEX node hold/break reaction study. Offline. Writes data/research/gex_node_reactions.json.
Day 2026-12-11 has no candles -> excluded (no OHLC to define touches/outcomes)."""
import sqlite3, json, os, math
import numpy as np
from scipy import stats, optimize
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DB = os.path.join(ROOT, "data", "gex.sqlite")
OUT = os.path.join(ROOT, "data", "research", "gex_node_reactions.json")
DAYS = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]
TOL, MOVE, WIN, COOL = 0.0003, 0.001, 30, 10
rng = np.random.default_rng(0)
con = sqlite3.connect(DB)

def load_day(day):
    c = np.array(con.execute("select t,o,h,l,c from candles_1m where day=? and rth=1 order by t", (day,)).fetchall(), float)
    # full-day closes for ATR/speed warmup is unnecessary; use RTH only
    snaps = con.execute("select ts,spot from gex_snapshots where day=? order by ts", (day,)).fetchall()
    lv = defaultdict(list)
    for ts, r, k, g in con.execute("select ts,rank,strike,gex from gex_levels where day=? order by ts,rank", (day,)):
        lv[ts].append((k, g))
    return c, snaps, lv

def est_flip(levels, spot):
    s = sorted(levels)
    cands = []
    for (k1, g1), (k2, g2) in zip(s, s[1:]):
        if g1 * g2 < 0:
            cands.append(k1 + (k2 - k1) * abs(g1) / (abs(g1) + abs(g2)))
    return min(cands, key=lambda x: abs(x - spot)) if cands else np.nan

def rolling_med(x, w=9):
    x = np.array(x, float); o = np.full(len(x), np.nan)
    for i in range(len(x)):
        seg = x[max(0, i - w + 1):i + 1]; seg = seg[~np.isnan(seg)]
        if len(seg): o[i] = np.median(seg)
    return o

def outcome(bars, i, K, from_above):
    n = len(bars)
    for j in range(i + 1, min(n, i + 1 + WIN)):
        h, l = bars[j, 2], bars[j, 3]
        if from_above: hold, brk = h >= K * (1 + MOVE), l <= K * (1 - MOVE)
        else: hold, brk = l <= K * (1 - MOVE), h >= K * (1 + MOVE)
        if hold and brk: return None
        if hold: return 1
        if brk: return 0
    return None

def tod(ms_idx):  # minutes since 9:30
    return 0 if ms_idx < 60 else (1 if ms_idx < 270 else 2)  # open<10:30, mid<14:00, late

events = []   # dicts
for day in DAYS:
    bars, snaps, lv = load_day(day)
    sts = np.array([s[0] for s in snaps]); spots = [s[1] for s in snaps]
    flips = rolling_med([est_flip(lv[t], sp) for t, sp in zip(sts, spots)])
    # per-snapshot dict strike->gex, listing history
    snapd = [dict(lv[t]) for t in sts]
    age = [dict() for _ in sts]
    for i in range(len(sts)):
        for k in snapd[i]:
            age[i][k] = (age[i - 1].get(k, 0) + 1) if i > 0 and k in snapd[i - 1] else 1
    tr = np.maximum.reduce([bars[:, 2] - bars[:, 3], np.abs(bars[:, 2] - np.r_[bars[0, 4], bars[:-1, 4]]), np.abs(bars[:, 3] - np.r_[bars[0, 4], bars[:-1, 4]])])
    last_ev = {}; touch = defaultdict(int)  # key (grp,K)
    for i in range(16, len(bars)):
        t = bars[i, 0]
        si = np.searchsorted(sts, t, side="right") - 1   # latest snapshot at/before bar open: no lookahead
        if si < 0 or t - sts[si] > 180000: continue
        nodes = snapd[si]; top = sum(abs(g) for g in nodes.values())
        spot = bars[i - 1, 4]; pc = bars[i - 1, 4]
        atr = tr[max(1, i - 14):i].mean()  # prior bars only
        if atr <= 0: continue
        ret5, ret15 = (pc - bars[i - 6, 4]) / atr, (pc - bars[i - 16, 4]) / atr
        cand = [("node", K) for K in nodes] + [("fake", float(K)) for K in range(int(spot * .99), int(spot * 1.01) + 2)
                if abs(K - spot) <= spot * .01 and float(K) not in nodes]
        ranks = {k: r + 1 for r, k in enumerate(sorted(nodes, key=lambda k: -abs(nodes[k])))}
        for grp, K in cand:
            h, l = bars[i, 2], bars[i, 3]
            if pc > K and l <= K * (1 + TOL): above = True
            elif pc < K and h >= K * (1 - TOL): above = False
            else: continue
            key = (day, grp, K)
            if key in last_ev and i - last_ev[key] < COOL: continue
            last_ev[key] = i; touch[key] += 1
            o = outcome(bars, i, K, above)
            e = dict(day=day, grp=grp, K=K, y=o, from_above=int(above), tod=tod(i), touch=touch[key],
                     round5=int(K % 5 == 0), speed5=ret5 * (-1 if above else 1), speed15=ret15 * (-1 if above else 1),
                     above_flip=(int(spot > flips[si]) if not np.isnan(flips[si]) else -1))
            if grp == "node":
                g = nodes[K]; a = age[si][K]
                back = si - 15
                g0 = abs(snapd[back][K]) if back >= 0 and K in snapd[back] else np.nan
                e.update(sign=int(g > 0), rank=ranks[K], lg=math.log(abs(g)), share=abs(g) / top, age=a,
                         trend=(math.log(abs(g) / g0) if g0 == g0 else 0.0))
            events.append(e)

nodes_ev = [e for e in events if e["grp"] == "node"]; fake_ev = [e for e in events if e["grp"] == "fake"]
def cnt(L): return dict(events=len(L), hold=sum(e["y"] == 1 for e in L), brk=sum(e["y"] == 0 for e in L), none=sum(e["y"] is None for e in L))
def post(h, n):
    a, b = 1 + h, 1 + n - h
    return dict(n=n, hold=h, rate=h / n if n else None, mean=a / (a + b), lo=float(stats.beta.ppf(.025, a, b)), hi=float(stats.beta.ppf(.975, a, b)))
def rate(L):
    r = [e for e in L if e["y"] is not None]; return post(sum(e["y"] for e in r), len(r))

# buckets
def q3(vals): return np.quantile(vals, [1 / 3, 2 / 3])
def bucketers():
    ages = [e["age"] for e in nodes_ev]; qa = q3(ages)
    sh = [e["share"] for e in nodes_ev]; qs = q3(sh)
    sp = [e["speed5"] for e in nodes_ev + fake_ev]; qp = q3(sp)
    return {
        "sign": lambda e: "pos_gex" if e["sign"] else "neg_gex",
        "rank": lambda e: "king" if e["rank"] == 1 else ("r2-3" if e["rank"] <= 3 else "r4-5"),
        "share": lambda e: "share_lo" if e["share"] <= qs[0] else ("share_mid" if e["share"] <= qs[1] else "share_hi"),
        "age": lambda e: "age_lo" if e["age"] <= qa[0] else ("age_mid" if e["age"] <= qa[1] else "age_hi"),
        "trend": lambda e: "growing" if e["trend"] > .1 else ("decaying" if e["trend"] < -.1 else "flat"),
        "approach": lambda e: "from_above" if e["from_above"] else "from_below",
        "speed5_toward": lambda e: "slow/away" if e["speed5"] <= qp[0] else ("mid" if e["speed5"] <= qp[1] else "fast_toward"),
        "flip_side": lambda e: {1: "spot>flip", 0: "spot<flip", -1: "no_flip"}[e["above_flip"]],
        "tod": lambda e: ["open<10:30", "mid", "late>14:00"][e["tod"]],
        "touch": lambda e: "1st" if e["touch"] == 1 else ("2nd" if e["touch"] == 2 else "3rd+"),
        "round5": lambda e: "round5" if e["round5"] else "non5",
    }, dict(age_q=qa.tolist(), share_q=qs.tolist(), speed_q=qp.tolist())
B, cuts = bucketers()

def table(L, fn, minn=8):
    g = defaultdict(list)
    for e in L: g[fn(e)].append(e)
    out, small = {}, []
    for k, v in g.items():
        r = rate(v)
        (small.append(v) if r["n"] < minn else out.__setitem__(k, dict(r, none=sum(e["y"] is None for e in v))))
    if small: out["collapsed_n<8"] = rate([e for v in small for e in v])
    return out

def diff_vs_rest(L, fn, key):
    a = [e for e in L if fn(e) == key and e["y"] is not None]; b = [e for e in L if fn(e) != key and e["y"] is not None]
    if len(a) < 8 or len(b) < 8: return None
    pa, pb = post(sum(e["y"] for e in a), len(a)), post(sum(e["y"] for e in b), len(b))
    sa = rng.beta(1 + pa["hold"], 1 + pa["n"] - pa["hold"], 20000); sb = rng.beta(1 + pb["hold"], 1 + pb["n"] - pb["hold"], 20000)
    d = sa - sb
    return dict(cov=None, bucket=key, n=pa["n"], rate=pa["rate"], rest_rate=pb["rate"], diff=float(d.mean()),
                lo=float(np.quantile(d, .025)), hi=float(np.quantile(d, .975)), p_pos=float((d > 0).mean()))

res = dict(config=dict(tol=TOL, move=MOVE, win_min=WIN, cooldown_min=COOL, days=DAYS,
                       note="12-11 excluded: GEX only, no candles. hold rate = hold/(hold+break); 'none' excluded"),
           counts=dict(node=cnt(nodes_ev), fake=cnt(fake_ev), by_day={d: dict(node=cnt([e for e in nodes_ev if e["day"] == d]), fake=cnt([e for e in fake_ev if e["day"] == d])) for d in DAYS}),
           cuts=cuts)
rn, rf = rate(nodes_ev), rate(fake_ev)
sn = rng.beta(1 + rn["hold"], 1 + rn["n"] - rn["hold"], 20000); sf = rng.beta(1 + rf["hold"], 1 + rf["n"] - rf["hold"], 20000)
res["node_hold"], res["fake_hold"] = rn, rf
res["edge_node_minus_fake"] = dict(diff=float((sn - sf).mean()), lo=float(np.quantile(sn - sf, .025)), hi=float(np.quantile(sn - sf, .975)))
res["tables_node"] = {c: table(nodes_ev, f) for c, f in B.items()}
res["tables_fake"] = {c: table(fake_ev, f) for c, f in B.items() if c in ("approach", "speed5_toward", "tod", "touch", "round5", "flip_side")}
eff = []
for c, f in B.items():
    for k in set(f(e) for e in nodes_ev):
        d = diff_vs_rest(nodes_ev, f, k)
        if d: d["cov"] = c; eff.append(d)
eff.sort(key=lambda d: -abs(d["diff"]) / max(1e-9, (d["hi"] - d["lo"]) / 3.92))
res["effects_node_vs_rest_ranked"] = eff[:12]
# node edge by approach vs fake same approach
res["edge_by_approach"] = {}
for ap in (0, 1):
    a = rate([e for e in nodes_ev if e["from_above"] == ap]); b = rate([e for e in fake_ev if e["from_above"] == ap])
    res["edge_by_approach"]["from_above" if ap else "from_below"] = dict(node=a, fake=b)

# logistic LODO (nodes with y in {0,1})
D = [e for e in nodes_ev if e["y"] is not None]
def feats(e):
    return [e["sign"], -(e["rank"]), e["lg"], e["share"], math.log1p(e["age"]), max(-1, min(1, e["trend"])), e["from_above"],
            e["speed5"], e["speed15"], e["above_flip"] == 1, e["tod"] == 0, e["tod"] == 2, math.log(e["touch"]), e["round5"]]
names = ["pos_gex", "neg_rank", "log_absgex", "share", "log_age", "trend", "from_above", "speed5_toward", "speed15_toward", "above_flip", "open", "late", "log_touch", "round5"]
X = np.array([feats(e) for e in D], float); print('nonfinite cols', np.where(~np.isfinite(X).all(0))[0], X.shape); y = np.array([e["y"] for e in D], float); days = np.array([e["day"] for e in D])
def fit(X, y, lam):
    def f(w):
        z = X @ w[1:] + w[0]; p = 1 / (1 + np.exp(-z))
        l = -np.sum(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12)) + .5 * lam * np.sum(w[1:] ** 2)
        gr = np.r_[np.sum(p - y), X.T @ (p - y) + lam * w[1:]]
        return l, gr
    return optimize.minimize(f, np.zeros(X.shape[1] + 1), jac=True, method="L-BFGS-B").x
def brier(p, y): return float(np.mean((p - y) ** 2))
def ll(p, y): p = np.clip(p, 1e-6, 1 - 1e-6); return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
lam = 20.0
oof, base = np.zeros(len(y)), np.zeros(len(y)); perday = {}
for d in DAYS:
    te = days == d; tr_ = ~te
    if te.sum() == 0 or tr_.sum() == 0: continue
    mu, sd = X[tr_].mean(0), X[tr_].std(0) + 1e-9
    w = fit((X[tr_] - mu) / sd, y[tr_], lam)
    oof[te] = 1 / (1 + np.exp(-(((X[te] - mu) / sd) @ w[1:] + w[0]))); base[te] = y[tr_].mean()
    perday[d] = dict(n=int(te.sum()), brier_model=brier(oof[te], y[te]), brier_base=brier(base[te], y[te]))
mu, sd = X.mean(0), X.std(0) + 1e-9; wf = fit((X - mu) / sd, y, lam)
cal = []
for lo, hi in zip(np.quantile(oof, [0, 1 / 3, 2 / 3]), list(np.quantile(oof, [1 / 3, 2 / 3])) + [2.0]):
    m = (oof >= lo) & (oof < hi); cal.append(dict(n=int(m.sum()), mean_pred=float(oof[m].mean()), obs_rate=float(y[m].mean())))
res["logistic_lodo"] = dict(lambda_=lam, n=len(y), base_rate=float(y.mean()), brier_model=brier(oof, y), brier_base=brier(base, y),
    brier_skill=1 - brier(oof, y) / brier(base, y), logloss_model=ll(oof, y), logloss_base=ll(base, y),
    logloss_skill=1 - ll(oof, y) / ll(base, y), calibration_3bin=cal, per_day=perday,
    std_coefs_full_fit=dict(zip(names, map(float, wf[1:]))))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(res, open(OUT, "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print(json.dumps({k: res[k] for k in ("counts", "node_hold", "fake_hold", "edge_node_minus_fake", "edge_by_approach")}, default=float)[:2500])
print(json.dumps(res["effects_node_vs_rest_ranked"][:8], default=float))
l = res["logistic_lodo"]; print({k: l[k] for k in ("n","base_rate","brier_skill","logloss_skill","calibration_3bin")})
