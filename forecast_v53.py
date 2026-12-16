"""5.3 shadow multi-horizon research. No alerts, orders or production promotion."""
from datetime import datetime,timezone,timedelta
from collections import Counter
import math
from forecast_v50 import (stamp,TZ,at_features,side,distance,wquantile,build_models,predict_all,metrics,calibration,calibrated,MODELS)
from evaluation_journal import number
from knowledge_bank_v52 import read,write
from knowledge_quality_v52 import audit
HORIZONS=('60m','1d','3d','5d','10d')
MIN_TRAIN=30
def cases_for(bank,h,now):
    result=[];seen=set()
    for r in sorted(bank['records'].values(),key=lambda r:stamp(r.get('at')) or now):
        f=r.get('features') or {}; at=stamp(r.get('at')); pub=stamp(r.get('published'))
        if r.get('duplicate') or r.get('feature_status')!='observed_first_scan' or not at or not pub or pub>at or at>now or f.get('direction') not in ('Positiv','Negativ') or not number(f.get('score')):continue
        o=r.get('outcomes',{}).get(h)
        if not o:continue
        sign=side(f)
        if h=='60m':
            available=stamp(o.get('end')); entry=stamp(o.get('entry_at'))
            best=o.get('favorable_pct'); worst=o.get('adverse_pct'); close=(o.get('close_returns') or {}).get('60')
            if not entry or entry<=at:continue
            basis='next_5m_open'
        else:
            available=stamp(o.get('available_at'))
            up=o.get('max_up_pct'); down=o.get('max_down_pct')
            if not number(up) or not number(down) or not number(o.get('close_pct')):continue
            best,worst=(up,down) if sign>0 else (-down,-up)
            close=sign*o['close_pct'];basis='adjusted_next_session_open'
        if not available or not at<available<=now or not all(number(x) for x in (best,worst,close)) or best<0 or worst>0 or not worst-1e-6<=close<=best+1e-6:continue
        session=at.astimezone(TZ).date().isoformat()
        key=(r.get('company'),session)
        if key in seen:continue
        seen.add(key)
        result.append(dict(id=r['id'],at=at.isoformat(),available_at=available.isoformat(),session=session,phase='initial',features=at_features(f,r['published'],at.isoformat()),basis=basis,outcome=dict(favorable_pct=best,adverse_pct=worst,close_pct=close,hit_up2=best>=2,hit_down2=worst<=-2)))
    return result
def train_before(cases,cutoff):
    return [r for r in cases if stamp(r['at'])<cutoff and stamp(r['available_at'])<cutoff][-1500:]
def forecasts(f,rows,coeff):
    # Keep directions separate; avoid learning positive news as negative examples.
    rows=[r for r in rows if side(r['features'])==side(f)]
    out=predict_all(f,rows,coeff)
    if not out:return {}
    same=[r for r in rows if r['features'].get('kind')==f.get('kind')]
    base=same if len(same)>=MIN_TRAIN else rows
    near=sorted(base,key=lambda r:distance(f,r['features']))[:80]
    for model,p in out.items():
        group=base if model=='A_cohort' else near
        weights=[1.]*len(group) if model=='A_cohort' else [math.exp(-max(0,distance(f,r['features']))) for r in group]
        closes=[r['outcome']['close_pct'] for r in group]
        p.update(expected_close=sum(x*w for x,w in zip(closes,weights))/sum(weights),close_low=wquantile(closes,weights,.1),close_high=wquantile(closes,weights,.9))
    return out
def stats(preds,model):
    s=metrics(preds,model)
    pairs=[(r['predictions'][model],r['outcome']) for r in preds if model in r['predictions']]
    if pairs:
        s['close_mae']=sum(abs(p['expected_close']-o['close_pct']) for p,o in pairs)/len(pairs)
        s['close_interval_coverage']=sum(p['close_low']<=o['close_pct']<=p['close_high'] for p,o in pairs)/len(pairs)
        s['close_bias']=sum(p['expected_close']-o['close_pct'] for p,o in pairs)/len(pairs)
    return s
def evaluate(cases):
    days=sorted({r['session'] for r in cases})
    if len(cases)<120 or len(days)<30:return dict(ready=False,status='insufficient_cases',cases=len(cases),days=len(days),directions=dict(Counter(r['features']['direction'] for r in cases)))
    # Selection and holdout use disjoint chronological periods. Purge selection
    # outcomes that mature after the start of the holdout.
    cut=days[int(len(days)*.75)]; cutoff=stamp(cut+'T00:00:00+00:00')-timedelta(hours=2)
    predictions=[];last=None
    for r in cases:
        day=r['session']
        if day!=last:
            t=stamp(r['at']).astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
            rows=train_before(cases,t); coeff={d:build_models([x for x in rows if x['features']['direction']==d]) for d in ('Positiv','Negativ')};last=day
        predictions.append(dict(r,predictions=forecasts(r['features'],rows,coeff[r['features']['direction']])))
    selection=[r for r in predictions if r['session']<cut and stamp(r['available_at'])<cutoff]
    hold=[r for r in predictions if r['session']>=cut]
    scores={m:stats(selection,m) for m in MODELS}
    eligible=[m for m in MODELS if scores[m]['n']>=30 and scores[m].get('coverage',0)>=.65]
    chosen=min(eligible,key=lambda m:(scores[m]['brier'],scores[m]['mae'],scores[m]['close_mae'])) if eligible else None
    bins={k:calibration(selection,chosen,k,y) if chosen else [] for k,y in [('p_up2','hit_up2'),('p_down2','hit_down2')]}
    for r in hold:
        p=r['predictions'].get(chosen)
        if p:r['predictions']['selected']=dict(p,**{k:calibrated(p[k],b) for k,b in bins.items()})
    validated=stats(hold,'selected');baseline=stats(hold,'A_cohort')
    same=all(('selected' in r['predictions'])==('A_cohort' in r['predictions']) for r in hold)
    ready=bool(chosen and same and validated['n']>=30 and baseline['n']>=30 and validated.get('coverage',0)>=.65 and validated['brier']<=baseline['brier'] and validated['mae']<=baseline['mae']*1.05 and validated['close_mae']<=baseline['close_mae']*1.05 and .65<=validated['interval_coverage']<=.95)
    return dict(ready=ready,status='validated_shadow' if ready else 'validation_pending',cases=len(cases),days=len(days),chosen=chosen,selection=scores,holdout={m:stats(hold,m) for m in MODELS},validated=validated,calibration=bins,holdout_start=cut,holdout_predictions=[dict(id=r['id'],at=r['at'],available_at=r['available_at'],outcome=r['outcome'],prediction=r['predictions'].get('selected')) for r in hold])
def run():
    now=datetime.now(timezone.utc); bank=read('knowledge_bank_v52.json',{})
    quality=audit(bank)
    reports={};datasets={}
    for h in HORIZONS:
        cases=cases_for(bank,h,now);datasets[h]=cases
        reports[h]=evaluate(cases) if quality['integrity_pass'] else dict(ready=False,status='integrity_failed',cases=len(cases))
    out=dict(version='5.3',generated_at=now.isoformat(),bank_generated_at=bank.get('generated_at'),mode='shadow',live_forecast_authorized=False,reports=reports)
    write('forecast_v53_report.json',out)
    write('forecast_v53_cases.json',dict(version='5.3',generated_at=now.isoformat(),cases=datasets))
    print({h:{k:r.get(k) for k in ('cases','status','ready','chosen')} for h,r in reports.items()})
if __name__=='__main__':run()
