"""GEX feature study. Offline. 12-11 has no candles -> gex_snapshots.spot is the price path (ATR there is a mean|dSpot| proxy)."""
import sqlite3, json, numpy as np
from scipy import stats
rng = np.random.default_rng(7)
db = sqlite3.connect('data/gex.sqlite')
DAYS = [r[0] for r in db.execute("select distinct day from gex_snapshots order by day")]
HZ = [5, 15, 30]; M = 60000
FEATS = ['net_gex','net_sign','dist_flip_pct','dist_flip_atr','above_flip','dist_king_pct','king_sign',
 'dist_pos_above_pct','dist_neg_below_pct','king_mig5','king_mig15','king_gexchg5','king_gexchg15',
 'n_changes10','dist_callwall_pct','dist_putwall_pct']
TARGS = ['r5','r15','r30','range15','touch']

def rows_for_day(day):
    snaps = db.execute("select ts,spot,call_wall,put_wall from gex_snapshots where day=? order by ts",(day,)).fetchall()
    lv = {}
    for ts,k,g in db.execute("select ts,strike,gex from gex_levels where day=? order by ts,rank",(day,)): lv.setdefault(ts,[]).append((k,g))
    ch = np.array([r[0] for r in db.execute("select ts from heatmap_changes where day=? order by ts",(day,))])
    cs = db.execute("select t,h,l,c from candles_1m where day=? and rth=1 order by t",(day,)).fetchall()
    if cs:
        a = np.array(cs,float); pt=a[:,0]+M; ph,pl,pc=a[:,1],a[:,2],a[:,3]
        pr = np.maximum(ph-pl, 0)  # bar ranges (TR proxy)
        src='candles'
    else:
        pt=np.array([s[0] for s in snaps],float); pc=np.array([s[1] for s in snaps]); ph=pl=pc; src='spot'
    ts_a = np.array([s[0] for s in snaps],float); sp = np.array([s[1] for s in snaps])
    # raw flip per snapshot
    rawflip = np.full(len(snaps), np.nan); king=np.full(len(snaps),np.nan); kg=np.full(len(snaps),np.nan); net=np.full(len(snaps),np.nan)
    for i,s in enumerate(snaps):
        L = sorted(lv.get(s[0],[]))
        if not L: continue
        ks=np.array([x[0] for x in L]); gs=np.array([x[1] for x in L])
        net[i]=gs.sum(); j=np.argmax(abs(gs)); king[i]=ks[j]; kg[i]=gs[j]
        for a_ in range(len(L)-1):
            if gs[a_]*gs[a_+1]<0:
                cand = ks[a_]+(ks[a_+1]-ks[a_])*(-gs[a_])/(gs[a_+1]-gs[a_])
                if np.isnan(rawflip[i]) or abs(cand-s[1])<abs(rawflip[i]-s[1]): rawflip[i]=cand
    flip = np.array([np.nanmedian(rawflip[max(0,i-8):i+1]) if np.any(~np.isnan(rawflip[max(0,i-8):i+1])) else np.nan for i in range(len(snaps))])
    out=[]
    for i,s in enumerate(snaps):
        t,spot,cw,pw = s
        if np.isnan(net[i]): continue
        # ATR (causal, 14 bars)
        if src=='candles':
            m = (pt<=t)&(pt>t-14*M); atr = pr[m].mean() if m.sum()>=5 else np.nan
        else:
            m = (ts_a<=t)&(ts_a>t-14*M); atr = np.abs(np.diff(sp[m])).mean() if m.sum()>=5 else np.nan
        L = sorted(lv[t]); ks=np.array([x[0] for x in L]); gs=np.array([x[1] for x in L])
        f = dict(day=day,ts=t,spot=spot)
        f['net_gex']=net[i]; f['net_sign']=np.sign(net[i])
        fl=flip[i]
        f['dist_flip_pct']=(spot-fl)/spot*100 if not np.isnan(fl) else np.nan
        f['dist_flip_atr']=(spot-fl)/atr if (not np.isnan(fl) and atr and atr>0) else np.nan
        f['above_flip']=float(spot>fl) if not np.isnan(fl) else np.nan
        f['dist_king_pct']=(king[i]-spot)/spot*100; f['king_sign']=np.sign(kg[i])
        up=[(k,g) for k,g in L if k>spot and g>0]; dn=[(k,g) for k,g in L if k<spot and g<0]
        f['dist_pos_above_pct']=(min(up)[0]-spot)/spot*100 if up else np.nan
        f['dist_neg_below_pct']=(max(dn)[0]-spot)/spot*100 if dn else np.nan
        for lag in (5,15):
            j = np.searchsorted(ts_a, t-lag*M, side='right')-1
            if j>=0 and ts_a[j]>=t-lag*M-90000 and not np.isnan(king[j]):
                f[f'king_mig{lag}']=king[i]-king[j]; f[f'king_gexchg{lag}']=(abs(kg[i])-abs(kg[j]))/abs(kg[j])
            else: f[f'king_mig{lag}']=np.nan; f[f'king_gexchg{lag}']=np.nan
        f['n_changes10']=float(((ch>t-10*M)&(ch<=t)).sum())
        f['dist_callwall_pct']=(cw-spot)/spot*100; f['dist_putwall_pct']=(pw-spot)/spot*100
        # targets
        for h in HZ:
            end=t+h*M; w=(pt>t)&(pt<=end)
            ok = w.sum()>0 and pt[w][-1]>=end-M
            f[f'r{h}']=np.log(pc[w][-1]/spot) if ok else np.nan
            if h==15: f['range15']=(ph[w].max()-pl[w].min())/spot if ok else np.nan
        # touch nearest node before 0.10% move away (30m cap); only if node within 0.30%
        d=np.abs(ks-spot); k0=ks[np.argmin(d)]; tv=np.nan
        if 0.0003<=abs(k0-spot)/spot<=0.003:
            w=np.where((pt>t)&(pt<=t+30*M))[0]
            if len(w) and pt[w][-1]>=t+29*M:
                for q in w:
                    touched = pl[q]<=k0<=ph[q]
                    away = abs(ph[q]/spot-1)>=0.001 or abs(pl[q]/spot-1)>=0.001
                    # same-bar ambiguity: count touch first only if node is inside 0.10% band
                    if touched and abs(k0-spot)/spot<0.001: tv=1.0;break
                    if away: tv=0.0;break
        f['touch']=tv
        f['_atr']=atr
        out.append(f)
    return out

R=[]; [R.extend(rows_for_day(d)) for d in DAYS]
col=lambda k: np.array([r.get(k,np.nan) for r in R],float)
day=np.array([r['day'] for r in R]); X={k:col(k) for k in FEATS}; Y={k:col(k) for k in TARGS}

def sp(x,y):
    m=~(np.isnan(x)|np.isnan(y))
    if m.sum()<30 or np.ptp(x[m])==0 or np.ptp(y[m])==0: return np.nan
    return stats.spearmanr(x[m],y[m])[0]

res={}; 
for f in FEATS:
    for t in TARGS:
        x,y=X[f],Y[t]; ic=sp(x,y)
        per={d:sp(x[day==d],y[day==d]) for d in DAYS}
        # LODO: held-out day IC sign == sign of IC on other 4 days
        agree=0; n=0
        for d in DAYS:
            tr=day!=d; a=sp(x[tr],y[tr]); b=per[d]
            if not(np.isnan(a) or np.isnan(b)): n+=1; agree+= (np.sign(a)==np.sign(b))
        bs=[]
        for _ in range(1000):
            pick=rng.choice(DAYS,len(DAYS)); idx=np.concatenate([np.where(day==d)[0] for d in pick])
            v=sp(x[idx],y[idx]); 
            if not np.isnan(v): bs.append(v)
        lo,hi=np.percentile(bs,[2.5,97.5]) if bs else (np.nan,np.nan)
        res[f'{f}|{t}']=dict(feature=f,target=t,ic=ic,ci=[lo,hi],ci_excludes_0=bool(lo>0 or hi<0),
            lodo=f'{agree}/{n}',per_day_ic={d:per[d] for d in DAYS},n=int((~(np.isnan(x)|np.isnan(y))).sum()))

# conditional P(up 15m)
cond=[]; up=(Y['r15']>0).astype(float); okr=~np.isnan(Y['r15'])
NEFF=15  # overlap deflator: 15m horizon on ~1m rows
def beta_ci(k,n,defl=1):
    k2,n2=k/defl,n/defl
    b=stats.beta(1+k2,1+n2-k2); return list(b.interval(0.95)), b.mean()
def add(name,mask):
    m=mask&okr; n=int(m.sum())
    if n<30: return
    k=int(up[m].sum()); ci,mean=beta_ci(k,n); cie,_=beta_ci(k,n,NEFF)
    pdays={d:(float(up[m&(day==d)].mean()) if (m&(day==d)).sum()>20 else None) for d in DAYS}
    cond.append(dict(bucket=name,n=n,p_up=k/n,post_mean=mean,ci95_naive=ci,ci95_effn=cie,per_day_pup=pdays))
for f in FEATS:
    x=X[f]; u=np.unique(x[~np.isnan(x)])
    if len(u)<=3:
        for v in u: add(f'{f}=={v:g}',x==v)
    else:
        q=np.nanpercentile(x,[33.3,66.7])
        for nm,mk in (('low',x<=q[0]),('mid',(x>q[0])&(x<=q[1])),('high',x>q[1])): add(f'{f}:{nm}',mk&~np.isnan(x))
for c in cond: c['away_from_half_naive']=bool(c['ci95_naive'][0]>.5 or c['ci95_naive'][1]<.5); c['away_from_half_effn']=bool(c['ci95_effn'][0]>.5 or c['ci95_effn'][1]<.5)

# regime vol
ab=X['above_flip']; reg={}
for t in ('range15',):
    pass
def regime(vals):
    m=~np.isnan(ab)&~np.isnan(vals); a=vals[m&(ab==1)]; b=vals[m&(ab==0)]
    pdd={d:(float(np.mean(vals[m&(ab==1)&(day==d)])/np.mean(vals[m&(ab==0)&(day==d)])) if (m&(ab==1)&(day==d)).sum()>10 and (m&(ab==0)&(day==d)).sum()>10 else None) for d in DAYS}
    bs=[]
    for _ in range(2000):
        pick=rng.choice(DAYS,len(DAYS)); A=np.concatenate([vals[m&(ab==1)&(day==d)] for d in pick]); B=np.concatenate([vals[m&(ab==0)&(day==d)] for d in pick])
        if len(A) and len(B): bs.append(A.mean()/B.mean())
    return dict(n_above=int(len(a)),n_below=int(len(b)),mean_above=float(a.mean()),mean_below=float(b.mean()),ratio_above_over_below=float(a.mean()/b.mean()),
        ratio_ci95_dayboot=list(np.percentile(bs,[2.5,97.5])),per_day_ratio=pdd,
        mannwhitney_p_naive=float(stats.mannwhitneyu(a,b)[1]))
reg['fwd_range15']=regime(Y['range15']); reg['abs_r15']=regime(np.abs(Y['r15'])); reg['abs_r5']=regime(np.abs(Y['r5']))
reg['frac_rows_above_flip']=float(np.nanmean(ab)); reg['frac_flip_nan']=float(np.isnan(ab).mean())
# regime by net sign too
ns=X['net_sign']; 
for nm,v in (('range15_by_net_sign_pos_over_neg',Y['range15']),):
    m=~np.isnan(v); reg[nm]=float(v[m&(ns>0)].mean()/v[m&(ns<0)].mean()) if (m&(ns<0)).sum() else None

meta=dict(days=DAYS,n_rows=len(R),rows_per_day={d:int((day==d).sum()) for d in DAYS},
 notes=['2026-12-11 uses gex_snapshots.spot as price path (no candles); its ATR is mean|dSpot| proxy, range15 is spot-path range (understates vs hi/lo).',
 'flip re-estimated from top5 strikes sign-change interpolation, causal rolling median of 9 snapshots; NaN when top5 has no sign change.',
 'IC CI: day-block bootstrap (5 days, 1000 reps) - very coarse with 5 days. LODO: sign of held-out-day IC vs IC on other 4 days.',
 f'ci95_effn deflates counts by {NEFF} for overlap.', 'touch: nearest top5 node within 0.03-0.30% of spot; 1 if touched before |move|>=0.10%, 30m cap, unresolved dropped.'],
 touch_base_rate=float(np.nanmean(Y['touch'])), touch_n=int((~np.isnan(Y['touch'])).sum()))
json.dump(dict(meta=meta,ic=list(res.values()),conditional=cond,regime=reg),open('data/research/gex_features.json','w'),indent=1,default=float)

print(meta['rows_per_day'],'touch',meta['touch_base_rate'],meta['touch_n'])
top=sorted(res.values(),key=lambda r:-abs(r['ic']) if not np.isnan(r['ic']) else 0)[:14]
for r in top: print(f"{r['feature']:20s}{r['target']:8s} ic={r['ic']:+.3f} ci=[{r['ci'][0]:+.3f},{r['ci'][1]:+.3f}] lodo={r['lodo']} n={r['n']}")
print('n CI-excl-0:',sum(r['ci_excludes_0'] for r in res.values()),'of',len(res))
print(json.dumps(reg,indent=0,default=float)[:1800])
for c in cond:
    if c['away_from_half_naive']: print(c['bucket'],c['n'],round(c['p_up'],3),[round(v,3) for v in c['ci95_naive']],'effn_away',c['away_from_half_effn'])
