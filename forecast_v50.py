"""Point-in-time 60-minute excursion forecasts. No network, no orders."""
from datetime import datetime,timedelta,timezone
from functools import lru_cache
from pathlib import Path
import json, math
import numpy as np
from potential_v48 import stamp,finite,TZ

PATH=Path(__file__).with_name('forecast_v50_cache.json')
MIN=30
FEATURES=('score','amount_revenue','amount_cap','market_cap_log','turnover_log','atr','margin','ret1','ret5','ret20','volume1','risk','financing','novelty','strategic','commercial','minutes_since_publication','reaction','relative_volume')
SCALES=(25,30,20,2,2,8,1,10,20,35,3,5,1,1,1,1,60,8,2)
MODELS=('A_cohort','B_similarity','C_logistic')
def num(v):return float(v) if finite(v) else None
def log(v):return math.log10(v) if finite(v) and v>0 else None
def feature_snapshot(item):
    c=item.get('market_context') or {}; r=c.get('research') or {}
    d=r.get('daily_risk') or {}; e=r.get('expectation') or {}; h=r.get('health') or {}
    p=item.get('company_profile') or {}; m=item.get('decision_metrics') or {}; risk=item.get('risk_v49') or {}; ff=r.get('features') or {}
    return dict(company=item.get('company'),kind=item.get('news_type') or 'Ej klassificerad',direction=item.get('direction'),
        score=num(item.get('news_score')),amount_revenue=num(m.get('annual_revenue_pct',m.get('revenue_pct'))),amount_cap=num(m.get('market_cap_pct')),
        market_cap_log=log(p.get('marketCap')),turnover_log=log(d.get('median_turnover_sek')),atr=num(d.get('atr14_pct')),margin=num(h.get('operatingMargins',p.get('operatingMargins'))),
        ret1=num((c.get('returns') or {}).get('1')),ret5=num((c.get('returns') or {}).get('5')),ret20=num((c.get('returns') or {}).get('20')),volume1=num(e.get('volume_1d_ratio')),
        risk=sum(x.get('severity',0) for x in risk.get('flags',[])) if risk else None,
        financing=int(bool((risk.get('financing') or {}).get('unresolved'))) if risk else None,
        novelty=int(not ff.get('previously_announced')) if ff else None,
        strategic=int(item.get('news_type')=='Strategiskt partnerskap') if item.get('news_type') else None,
        commercial=int(bool(ff.get('available') or ff.get('recurring') or ff.get('record_order') or ff.get('expansion'))) if ff else None)
def at_features(features,published,at,obs=None):
    f=dict(features); pub=stamp(published); t=stamp(at)
    f['minutes_since_publication']=min(1440,max(0,(t-pub).total_seconds()/60)) if pub and t else None
    if obs:
        f['reaction']=num(obs.get('change_pct')); f['relative_volume']=num(obs.get('relative_volume'))
    return f
def side(f):return -1 if f.get('direction')=='Negativ' else 1
def vec(f):
    a=[]; missing=[]
    for k,s in zip(FEATURES,SCALES):
        v=f.get(k); ok=finite(v)
        a.append(max(-5,min(5,float(v)/s)) if ok else 0)
        missing.append(0 if ok else 1)
    return np.array(a+missing+[float(side(f)),float(f.get('kind') in ('Order','Förvärv','Strategiskt partnerskap')),float(f.get('kind') in ('Produktlansering','Kommersiell produktlansering'))])
def distance(a,b):
    pairs=[((float(a[k])-float(b[k]))/s)**2 for k,s in zip(FEATURES,SCALES) if finite(a.get(k)) and finite(b.get(k))]
    # Missing inputs are not treated as identical; explicitly penalise sparse matches.
    return (math.sqrt(sum(min(x,25) for x in pairs)/len(pairs)) if pairs else 4)+0.04*(len(FEATURES)-len(pairs))+(.8 if a.get('kind')!=b.get('kind') else 0)+(.7 if side(a)!=side(b) else 0)-(.25 if a.get('company') and a.get('company')==b.get('company') else 0)
def wquantile(values,weights,q):
    ix=np.argsort(values); v=np.asarray(values)[ix]; w=np.asarray(weights)[ix]; c=np.cumsum(w)/sum(w)
    return float(v[min(len(v)-1,int(np.searchsorted(c,q)))])
def distribution(rows,weights):
    up=[r['outcome']['favorable_pct'] for r in rows]; down=[r['outcome']['adverse_pct'] for r in rows]
    w=np.asarray(weights,dtype=float); total=float(w.sum()); neff=total**2/float((w*w).sum())
    if neff<12:return None
    # Jeffreys-like shrinkage in effective sample units; not a confidence guarantee.
    def prob(vals,fn):return (float(sum(w*np.array([fn(x) for x in vals])))/total*neff+.5)/(neff+1)
    return dict(n=len(rows),effective_n=round(neff,1),p_up2=prob(up,lambda x:x>=2),p_down2=prob(down,lambda x:x<=-2),
        low=wquantile(up,w,.1),mid=wquantile(up,w,.5),high=wquantile(up,w,.9),median_adverse=wquantile(down,w,.5))
def sigmoid(v):return 1/(1+np.exp(-np.clip(v,-30,30)))
def fit_logistic(rows,key):
    if len(rows)<80:return None
    y=np.array([r['outcome'][key] for r in rows],dtype=float)
    if min(y.sum(),len(y)-y.sum())<10:return None
    x=np.array([vec(r['features']) for r in rows]); x=np.column_stack([np.ones(len(x)),x])
    w=np.zeros(x.shape[1])
    for _ in range(160):
        grad=x.T@(sigmoid(x@w)-y)/len(y)+.08*np.r_[0,w[1:]]
        w-=.12*grad
    return w.tolist()
def training_cases(cases,asof,phase):
    t=stamp(asof)
    if not t:return []
    candidates=[r for r in cases if r.get('phase')==phase and stamp(r.get('at')) and stamp(r.get('available_at')) and stamp(r['at'])<t and stamp(r['available_at'])<t]
    # One case per company/session/phase to avoid overweighting clustered news.
    unique={}
    for r in sorted(candidates,key=lambda x:x['at']):
        k=(r['features'].get('company'),r.get('session'))
        unique.setdefault(k,r)
    return list(unique.values())[-1500:]
def build_models(rows):
    return {'up':fit_logistic(rows,'hit_up2'),'down':fit_logistic(rows,'hit_down2')}
def predict_all(features,rows,coeff=None):
    if len(rows)<MIN:return {}
    same=[r for r in rows if r['features'].get('kind')==features.get('kind') and side(r['features'])==side(features)]
    base=same if len(same)>=MIN else [r for r in rows if side(r['features'])==side(features)]
    if len(base)<MIN:return {}
    a=distribution(base,[1]*len(base))
    near=sorted(base if len(same)>=MIN else rows,key=lambda r:distance(features,r['features']))[:80]
    b=distribution(near,[math.exp(-max(0,distance(features,r['features']))) for r in near])
    out={}
    if a:out['A_cohort']=a
    if b:out['B_similarity']=b
    if b and coeff and coeff.get('up') is not None and coeff.get('down') is not None:
        x=np.r_[1,vec(features)]
        out['C_logistic']=dict(b,p_up2=float(sigmoid(x@np.array(coeff['up']))),p_down2=float(sigmoid(x@np.array(coeff['down']))))
    return out
def metrics(preds,model):
    rows=[(r['predictions'][model],r['outcome']) for r in preds if model in r['predictions']]
    if not rows:return {'n':0}
    n=len(rows)
    return dict(n=n,coverage=n/len(preds),brier=sum(((p['p_up2']-o['hit_up2'])**2+(p['p_down2']-o['hit_down2'])**2)/2 for p,o in rows)/n,
        mae=sum(abs(p['mid']-o['favorable_pct']) for p,o in rows)/n,interval_coverage=sum(p['low']<=o['favorable_pct']<=p['high'] for p,o in rows)/n,
        bias=sum(p['mid']-o['favorable_pct'] for p,o in rows)/n)
def calibration(preds,model,key,hit):
    buckets=[]
    for i in range(5):
        a=[(r['predictions'][model][key],r['outcome'][hit]) for r in preds if model in r['predictions'] and min(4,int(r['predictions'][model][key]*5))==i]
        if a:buckets.append(dict(bin=i,n=len(a),forecast=sum(p for p,y in a)/len(a),observed=sum(y for p,y in a)/len(a)))
    return buckets
def calibrated(p,bins):
    b=next((x for x in bins if x['bin']==min(4,int(p*5)) and x['n']>=20),None)
    return (b['observed']*b['n']+p*20)/(b['n']+20) if b else p
def walk_forward(cases,phase):
    preds=[]; last=None; rows=[]; coeff={}; tested=set()
    # Freeze all training at the start of each exchange day, not the current case.
    for r in sorted((x for x in cases if x.get('phase')==phase),key=lambda x:x['at']):
        at=stamp(r['at'])
        if not at:continue
        key=(r['features'].get('company'),r.get('session'))
        if key in tested:continue
        tested.add(key)
        day=at.astimezone(TZ).date()
        if day!=last:
            cutoff=at.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
            rows=training_cases(cases,cutoff.isoformat(),phase); coeff=build_models(rows); last=day
        preds.append(dict(id=r['id'],at=r['at'],session=r['session'],outcome=r['outcome'],predictions=predict_all(r['features'],rows,coeff)))
    # Chronological split by complete sessions: model selection and calibration, then untouched holdout.
    days=sorted({r['session'] for r in preds})
    cut=days[min(len(days)-1,int(len(days)*.75))] if days else ''
    select=[r for r in preds if r['session']<cut]; test=[r for r in preds if r['session']>=cut]
    scores={m:metrics(select,m) for m in MODELS}
    eligible=[m for m in MODELS if scores[m]['n']>=30 and scores[m].get('coverage',0)>=.65]
    chosen=min(eligible,key=lambda m:(scores[m]['brier'],scores[m]['mae'])) if eligible else None
    bins={k:calibration(select,chosen,k,h) if chosen else [] for k,h in [('p_up2','hit_up2'),('p_down2','hit_down2')]}
    hold=[]
    for r in test:
        p={m:dict(v) for m,v in r['predictions'].items()}
        if chosen in p:
            p[chosen+'_calibrated']=dict(p[chosen],**{k:calibrated(p[chosen][k],bins[k]) for k in bins})
        hold.append(dict(r,predictions=p))
    h={m:metrics(hold,m) for m in MODELS}
    validated=metrics(hold,chosen+'_calibrated') if chosen else {'n':0}
    baseline=h['A_cohort']
    same_cases=bool(chosen) and all(('A_cohort' in r['predictions'])==(chosen+'_calibrated' in r['predictions']) for r in hold)
    ready=bool(chosen and same_cases and validated['n']>=30 and baseline['n']>=30 and validated.get('coverage',0)>=.65 and validated['brier']<=baseline['brier'] and validated['mae']<=baseline['mae']*1.05 and .65<=validated['interval_coverage']<=.95)
    return dict(phase=phase,cases=len(preds),selection=scores,holdout=h,chosen=chosen,calibration=bins,validated=validated,ready=ready,holdout_start=cut,holdout_predictions=hold)
@lru_cache(maxsize=1)
def load_cache():
    try:
        c=json.loads(PATH.read_text(encoding='utf-8'))
        return c if c.get('version')=='5.0' else {}
    except (OSError,ValueError,TypeError):return {}
def forecast(item,asof,obs=None,cache=None,phase=None):
    f=at_features(feature_snapshot(item),item.get('published'),asof,obs)
    phase=phase or ('update' if obs else 'initial')
    out=dict(version='5.0',phase=phase,at=str(asof),status='Otillräckligt historiskt underlag',horizon_minutes=60)
    if item.get('direction') not in ('Positiv','Negativ') or item.get('publication_precision')!='exact':return out
    if obs:
        t=stamp(asof); end=stamp(obs.get('bar_end')); checked=stamp(obs.get('checked_at'))
        if not t or not end or not checked or not end<=checked<=t or not timedelta(0)<=t-end<=timedelta(minutes=30):
            out['status']='Avstår – kursobservation inaktuell eller ej verifierad';return out
    if (item.get('risk_v49') or {}).get('forecast_hold'):
        out['status']='Avstår – hög identifierad risk';return out
    cache=load_cache() if cache is None else cache
    generated=stamp(cache.get('generated_at')); now=stamp(asof)
    if not generated or not now or generated>=now or now-generated>timedelta(days=5):return out
    rows=training_cases(cache.get('cases',[]),asof,phase)
    report=(cache.get('reports') or {}).get(phase) or {}
    models=predict_all(f,rows,(cache.get('coefficients') or {}).get(phase))
    chosen=report.get('chosen')
    out.update(n=len(rows),model=chosen,cache_at=cache.get('generated_at'))
    if chosen not in models or not report.get('ready'):
        out['status']='Skuggmodell – väntar på oberoende validering'
        return out
    p=dict(models[chosen])
    for k,b in report.get('calibration',{}).items():p[k]=calibrated(p[k],b)
    out.update(status='Historiskt validerad modell (stapelproxy)',prediction=p,validation_n=report['validated']['n'])
    if obs:out['quote_asof']=obs.get('bar_end')
    return out
