"""5.4 production presentation contract. Fail closed; research never grants live approval."""
from datetime import datetime,timezone,timedelta
from functools import lru_cache
from forecast_v50 import stamp,at_features,feature_snapshot
from knowledge_bank_v52 import read
from news_presentation import number,pct,local_time
HORIZONS=(('60m','60 min'),('1d','1 dag'),('3d','3 dagar'),('5d','5 dagar'),('10d','10 dagar'))
@lru_cache(maxsize=1)
def inputs():
    return read('forecast_registry_v53.json',{}),read('forecast_dynamic_v53.json',{}),read('forecast_live_approval_v54.json',{})
def forecast(item,now,obs=None,registry=None,report=None,approval=None):
    if registry is None or report is None or approval is None:registry,report,approval=inputs()
    phase='update' if obs else 'initial'
    direction=item.get('direction')
    out=dict(version='5.4',at=now.isoformat(),phase=phase,direction=direction,quote_asof=obs.get('bar_end') if obs else None,horizons={})
    f=at_features(feature_snapshot(item),item.get('published'),now.isoformat(),obs)
    pub=stamp(item.get('published'))
    reason=None
    if not pub or pub>now or item.get('publication_precision')!='exact' or direction not in ('Positiv','Negativ'):reason='Ingen entydig riktning eller publiceringstid'
    if (item.get('risk_v49') or {}).get('forecast_hold'):reason='Avstår – hög risk'
    if obs:
        end=stamp(obs.get('bar_end')); checked=stamp(obs.get('checked_at'))
        if not end or not checked or not end<=checked<=now or now-end>timedelta(minutes=30) or not number(obs.get('change_pct')) or not number(obs.get('relative_volume')):reason='Kursdata saknas eller är inaktuell'
    for h,label in HORIZONS:
        slot=phase+':'+h
        evidence=(report.get('results',{}).get(phase,{}) or {}).get(h,{})
        bundle=(registry.get('slots',{}).get(slot) or {}).get('incumbent') or {}
        approved=(approval.get('slots') or {}).get(slot) or {}
        trained=stamp(bundle.get('trained_at')); reviewed=stamp(approved.get('approved_at'))
        row=dict(status=reason or 'Inväntar validering',cases=evidence.get('cases',0))
        out['horizons'][h]=row
        # Explicit per-model approval after independent prospective review.
        if reason or not bundle or not evidence.get('ready') or not trained or not timedelta(0)<=now-trained<=timedelta(days=30):continue
        if not reviewed or not trained<=reviewed<=now or approval.get('version')!='5.4' or approved.get('model_id')!=bundle.get('model_id') or approved.get('approved') is not True:continue
        from forecast_dynamic_v53 import predict
        p=predict(bundle,f)
        if not p or not all(number(p.get(k)) for k in ('mid','p_up2','p_down2','median_adverse','expected_close','low','high','n','effective_n')):continue
        if not (0<=p['p_up2']<=1 and 0<=p['p_down2']<=1 and 0<=p['low']<=p['mid']<=p['high'] and p['median_adverse']<=0 and p['n']>=30 and p['effective_n']>=12):continue
        row.update(status='Godkänd modell',prediction=p,model_id=bundle['model_id'],validation_n=bundle['validation']['n'])
    if not reason and not obs:
        from forecast_reference_v54 import reference
        for h,_ in HORIZONS:
            row=out['horizons'][h]
            if not row.get('prediction'):
                ref=reference(item,now,h)
                if ref:row.update(reference=ref,cases=ref['n'])
    return out
def rows(item,now,legacy=None):
    obj=item.get('forecast_v54') or {}
    at=stamp(obj.get('at')); quote=stamp(obj.get('quote_asof'))
    direction=item.get('direction')
    bear=direction=='Negativ'; sign=-1 if bear else 1
    risk=(item.get('risk_v49') or {}).get('forecast_hold')
    result=[]
    for h,label in HORIZONS:
        r=(obj.get('horizons') or {}).get(h,{})
        p=r.get('prediction') if obj.get('version')=='5.4' and r.get('status')=='Godkänd modell' and obj.get('direction')==direction and not risk else None
        fresh=bool(at and timedelta(0)<=now-at<=timedelta(minutes=30 if h=='60m' else 1440))
        if obj.get('phase')=='update' and h=='60m':fresh=fresh and bool(quote and timedelta(0)<=now-quote<=timedelta(minutes=30))
        source='5.3'
        if h=='60m' and not p and legacy and not risk:
            p=legacy;fresh=True;source='5.0 reserv'
        if not p and not risk and direction in ('Positiv','Negativ'):
            ref=r.get('reference') if obj.get('direction')==direction else None
            if not ref:
                from forecast_reference_v54 import reference,price_reference
                ref=reference(item,now,h)
            if ref:
                p=ref;source=ref.get('reference_kind','Liknande nyheter');fresh=False
        if p and all(number(p.get(k)) for k in ('mid','p_up2','p_down2','median_adverse','low','high','n')):
            status='Preliminär · ej validerad' if source not in ('5.3','5.0 reserv') else 'Aktuell' if fresh else 'Historisk – ej aktuell'
            result.append(dict(horizon=h,label=label,status=status,source=source,upside=pct(p['mid'] if not bear else -p['median_adverse']),downside=pct(p['median_adverse'] if not bear else -p['mid']),potential=pct(sign*p['mid']),chance=f"{100*p['p_up2']:.0f} %",risk=f"{100*p['p_down2']:.0f} %",adverse=pct(sign*p['median_adverse']),close=pct(sign*p.get('expected_close')) if number(p.get('expected_close')) else '–',interval=pct(sign*(p['high'] if bear else p['low']))+' / '+pct(sign*(p['low'] if bear else p['high'])),n=p['n'],effective_n=p.get('effective_n'),validation_n=r.get('validation_n'),at='Historik före nyheten' if source not in ('5.3','5.0 reserv') else local_time(obj.get('at')) if source=='5.3' else local_time((item.get('forecast_v50') or {}).get('at')),basis='Nästa 5-minutersöppning' if h=='60m' else 'Nästa handelsdags öppning',phase=obj.get('phase') if source=='5.3' else (item.get('forecast_v50') or {}).get('phase')))
        else:result.append(dict(horizon=h,label=label,status='Avstår – hög risk' if risk else r.get('status','Inväntar validering'),cases=r.get('cases',0)))
    return result
def exit_context(item,observation,now):
    if (item.get('risk_v49') or {}).get('forecast_hold'):return 'Förhöjd risk – kontrollera befintlig Smart Exit.'
    end=stamp((observation or {}).get('bar_end'))
    if not end or not timedelta(0)<=now-end<=timedelta(minutes=30):return 'Inväntar aktuell kursobservation.'
    momentum=(observation or {}).get('momentum')
    direction=item.get('direction')
    if direction not in ('Positiv','Negativ') or momentum not in ('Positivt','Negativt','Neutralt'):return 'Ingen entydig trendbedömning.'
    aligned=momentum==('Positivt' if direction=='Positiv' else 'Negativt')
    return 'Momentum i signalens riktning – följ Smart Exit.' if aligned else 'Momentum bekräftar inte riktningen – kontrollera Smart Exit.'
