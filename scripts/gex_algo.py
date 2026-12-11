"""GEX King-Magnet algo, offline. No network calls.

Built from research (data/research/*.json):
  - dist_king_pct predicts r15/r30 drift toward the king node (largest |gex| strike), sign-stable 5/5 days.
  - Forward range ~0.67x above estimated flip (pinned) vs below (trending).
  - Node hold vs break: no edge over random strikes -> no node-fade rule.

Rule family (params picked by grid search on training days only):
  entry  : spot at least THR% away from king node, previous K bars not already moving away; side = toward king.
  regime : 'all' | 'below' (only below flip / flip unknown -> trending) | 'above'.
  exit   : target = TGT fraction of distance to king; stop = STOP x ATR14; time stop 30 min.
Validation: leave-one-day-out walk-forward. Baseline: same entries, random side (permutation).
Output: data/gex_algo.json
"""
import sqlite3, json, itertools, numpy as np
from zoneinfo import ZoneInfo
from datetime import datetime

DB = 'data/gex.sqlite'; OUT = 'data/gex_algo.json'
M = 60000; ET = ZoneInfo('America/New_York')
GRID = dict(thr=[0.10, 0.15, 0.25, 0.35], tgt=[0.5, 0.8, 1.0], stop=[1.5, 2.5, 4.0], regime=['all', 'below', 'above'])
TSTOP = 30; COOLDOWN = 10
rng = np.random.default_rng(11)
db = sqlite3.connect(DB)


def et_min(t):
    d = datetime.fromtimestamp(t / 1000, ET); return d.hour * 60 + d.minute


def gex_state(day):
    """Per snapshot: ts, king strike, king gex, smoothed flip."""
    lv = {}
    for ts, k, g in db.execute("select ts,strike,gex from gex_levels where day=? order by ts,rank", (day,)):
        lv.setdefault(ts, []).append((k, g))
    snaps = db.execute("select ts,spot from gex_snapshots where day=? order by ts", (day,)).fetchall()
    ts_l, king, kg, raw = [], [], [], []
    for ts, spot in snaps:
        L = sorted(lv.get(ts, []))
        if not L: continue
        ks = np.array([x[0] for x in L]); gs = np.array([x[1] for x in L]); j = int(np.argmax(abs(gs)))
        fl = np.nan
        for a in range(len(L) - 1):
            if gs[a] * gs[a + 1] < 0:
                c = ks[a] + (ks[a + 1] - ks[a]) * (-gs[a]) / (gs[a + 1] - gs[a])
                if np.isnan(fl) or abs(c - spot) < abs(fl - spot): fl = c
        ts_l.append(ts); king.append(ks[j]); kg.append(gs[j]); raw.append(fl)
    raw = np.array(raw)
    flip = np.array([np.nanmedian(raw[max(0, i - 8):i + 1]) if np.any(~np.isnan(raw[max(0, i - 8):i + 1])) else np.nan
                     for i in range(len(raw))])
    return np.array(ts_l, float), np.array(king), np.array(kg), flip


def bars(day):
    cs = db.execute("select t,o,h,l,c from candles_1m where day=? and rth=1 order by t", (day,)).fetchall()
    if len(cs) >= 300:
        return np.array(cs, float), 'candles'
    sp = db.execute("select ts,spot from gex_snapshots where day=? order by ts", (day,)).fetchall()
    a = np.array([(t, s, s, s, s) for t, s in sp], float)  # spot proxy, bar close = snapshot time
    a[:, 0] -= M
    return a, 'spot'


def prepare(day):
    a, src = bars(day)
    ts, king, kg, flip = gex_state(day)
    if not len(ts): return None
    t, o, h, l, c = a.T; close_t = t + M
    tr = np.maximum(h - l, np.abs(np.diff(c, prepend=c[0])))
    atr = np.array([tr[max(0, i - 13):i + 1].mean() for i in range(len(c))])
    j = np.searchsorted(ts, close_t, side='right') - 1          # latest snapshot at/before bar close: no lookahead
    ok = (j >= 0)
    jj = np.clip(j, 0, None)
    return dict(day=day, src=src, t=t, h=h, l=l, c=c, atr=atr, ok=ok & (close_t - ts[jj] <= 3 * M),
                king=king[jj], kg=kg[jj], flip=flip[jj], mins=np.array([et_min(x) for x in t]))


def run(D, p, side_override=None):
    """Simulate one day. Returns list of trades (bp pnl on spot)."""
    tr = []; i = 15; n = len(D['c'])
    while i < n - 1:
        if not D['ok'][i] or not (585 <= D['mins'][i] <= 920):  # 09:45..15:20 ET entries
            i += 1; continue
        c = D['c'][i]; k = D['king'][i]; dist = (k - c) / c * 100
        fl = D['flip'][i]; below = np.isnan(fl) or c < fl
        reg_ok = p['regime'] == 'all' or (p['regime'] == 'below' and below) or (p['regime'] == 'above' and not below)
        momentum_away = np.sign(c - D['c'][i - 3]) == -np.sign(dist) and abs(c - D['c'][i - 3]) > D['atr'][i]
        if abs(dist) < p['thr'] or not reg_ok or momentum_away:
            i += 1; continue
        side = int(np.sign(dist)) if side_override is None else side_override(i)
        tgt = c + side * abs(k - c) * p['tgt']; stp = c - side * p['stop'] * D['atr'][i]
        ex, why, q = None, 'time', i + 1
        for q in range(i + 1, min(n, i + 1 + TSTOP)):
            hit_s = D['l'][q] <= stp if side > 0 else D['h'][q] >= stp
            hit_t = D['h'][q] >= tgt if side > 0 else D['l'][q] <= tgt
            if hit_s: ex, why = stp, 'stop'; break          # stop first if both in bar (conservative)
            if hit_t: ex, why = tgt, 'target'; break
        if ex is None: ex = D['c'][q]
        pnl = side * (ex - c) / c * 1e4
        tr.append(dict(t=int(D['t'][i] + M), side=side, entry=round(c, 2), exit=round(float(ex), 2), exit_t=int(D['t'][q] + M),
                       why=why, pnl_bp=round(float(pnl), 2), king=float(k), dist_pct=round(float(dist), 3),
                       regime='below' if below else 'above'))
        i = q + COOLDOWN
    return tr


def score(trades):
    if len(trades) < 3: return -1e9
    p = np.array([x['pnl_bp'] for x in trades]); return p.mean() * np.sqrt(len(p)) / (p.std() + 5)  # shrunk t-like


def params():
    for v in itertools.product(*GRID.values()): yield dict(zip(GRID.keys(), v))


def summarize(tr):
    if not tr: return dict(n=0)
    p = np.array([x['pnl_bp'] for x in tr]); w = int((p > 0).sum()); n = len(p)
    from scipy.stats import beta
    boots = [rng.choice(p, n).mean() for _ in range(4000)]
    return dict(n=n, wins=w, win_rate=round(w / n, 3), win_ci=[round(beta.ppf(.025, w + 1, n - w + 1), 3), round(beta.ppf(.975, w + 1, n - w + 1), 3)],
                exp_bp=round(p.mean(), 2), exp_ci=[round(float(np.percentile(boots, 2.5)), 2), round(float(np.percentile(boots, 97.5)), 2)],
                total_bp=round(p.sum(), 1), targets=sum(x['why'] == 'target' for x in tr), stops=sum(x['why'] == 'stop' for x in tr))


def main():
    days = [r[0] for r in db.execute("select distinct day from gex_snapshots order by day")]
    data = {d: prepare(d) for d in days}; data = {d: v for d, v in data.items() if v}
    cdays = [d for d in data if data[d]['src'] == 'candles']
    # leave-one-day-out walk-forward
    oos, folds = [], []
    for test in cdays:
        train = [d for d in cdays if d != test]
        best = max(params(), key=lambda p: score([x for d in train for x in run(data[d], p)]))
        t = run(data[test], best); oos += t
        # baseline: same entry logic, random side
        folds.append(dict(test=test, params=best, oos=summarize(t)))
    # permutation baseline on OOS entries: random sides
    p_oos = np.array([x['pnl_bp'] for x in oos])
    perm = []
    for _ in range(2000):
        tot = 0
        for f in folds:
            D = data[f['test']]; tot += sum(x['pnl_bp'] for x in run(D, f['params'], side_override=lambda i: rng.choice([-1, 1])))
        perm.append(tot)
        if _ >= 300: break  # enough for a coarse p
    perm = np.array(perm); pval = float((perm >= p_oos.sum()).mean()) if len(p_oos) else None
    final = max(params(), key=lambda p: score([x for d in cdays for x in run(data[d], p)]))
    signals = {d: run(data[d], final) for d in data}
    out = dict(
        note='Leave-one-day-out walk-forward over %d candle days. Sample tiny: directional evidence only. Stop-first on ambiguous bars.' % len(cdays),
        grid=GRID, folds=folds, oos=summarize(oos), random_side_perm=dict(p_value=pval, n_perm=len(perm),
        mean_total_bp=round(float(perm.mean()), 1)), final_params=final,
        in_sample=summarize([x for d in cdays for x in signals[d]]),
        signals=signals, spot_proxy_days=[d for d in data if data[d]['src'] == 'spot'])
    json.dump(out, open(OUT, 'w'), indent=1)
    print(json.dumps({k: out[k] for k in ('oos', 'random_side_perm', 'final_params', 'in_sample')}, indent=1))
    for f in folds: print(f['test'], f['params'], f['oos'])


if __name__ == '__main__':
    main()
