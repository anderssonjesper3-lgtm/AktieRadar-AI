"""Shared presentation and alert eligibility for news radar."""
import math
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

def number(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)

def short(value,limit):
    value=' '.join(str(value or '').split())
    return value if len(value)<=limit else value[:limit-1].rstrip()+'…'

def sv_number(value,decimals=2):
    return f'{value:,.{decimals}f}'.rstrip('0').rstrip('.').replace(',',' ').replace('.',',') if decimals else f'{value:,.0f}'.replace(',',' ')

def local_time(value,exact=True):
    try:
        dt=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if not exact:return dt.date().isoformat()+' (tid okänd)'
        if dt.tzinfo is None:return 'Tid ej verifierad'
        return dt.astimezone(ZoneInfo('Europe/Stockholm')).strftime('%d/%m %H:%M')
    except (TypeError,ValueError):
        return 'Tid ej verifierad'

def direction_label(item):
    return {'Positiv':'BULL','Negativ':'BEAR','Blandad':'BLANDAD','Osäker':'OSÄKER','Neutral':'NEUTRAL'}.get(item.get('direction'),'OKLAR')

def financial_rows(item):
    m=item.get('decision_metrics') or {}
    rows=[]
    def money(key,label,currency):
        v=m.get(key)
        if number(v) and currency:
            display=sv_number(v/1e6)+' M'+currency if abs(v)>=1e6 else sv_number(v,0)+' '+currency
            rows.append((label,display))
    def pct(key,label):
        if number(m.get(key)):rows.append((label,sv_number(m[key])+' %'))
    currency=m.get('currency')
    money('amount',m.get('amount_label','Belopp'),currency)
    if number(m.get('duration_years')):rows.append(('Avtalstid',sv_number(m['duration_years'],0)+' år'))
    money('annual_amount','Genomsnitt per år',currency)
    pct('revenue_pct','Avtalsvärde / årsomsättning')
    pct('annual_revenue_pct','Årligt snitt / årsomsättning')
    pct('market_cap_pct','Belopp / börsvärde')
    profile=item.get('company_profile') or {}
    rates=profile.get('_fx_rates') or {}
    if currency and any(k in m for k in ('revenue_pct','market_cap_pct')):
        for target in sorted({profile.get('financialCurrency') or '',profile.get('currency') or ''}-{currency,''}):
            from market_context import converted
            rate=converted(1,currency,target,rates)
            if rate is not None:
                dates=[rates[c]['date'] for c in (currency,target) if c!='SEK' and c in rates]
                rows.append(('Valutakurs (historisk)',f"1 {currency} ≈ {sv_number(rate,4)} {target} · {min(dates) if dates else ''}"))
    money('capital_release','Frigjort överskottskapital',m.get('capital_currency'))
    pct('capital_to_market_cap_pct','Frigjort kapital / börsvärde')
    return rows

def decision_view(item):
    from forecast_v50 import feature_snapshot
    facts=[short(f,320) for f in (item.get('decision_facts') or [item.get('summary_sv') or item.get('title')]) if f]
    excerpts=[short(e,420) for e in item.get('decision_evidence',[]) if e]
    return dict(features_v50=feature_snapshot(item),company=item.get('company','Okänt bolag'),title=short(item.get('title'),300),
        side=direction_label(item),score=item.get('news_score'),kind=item.get('news_type') or 'Nyhet',
        signal=item.get('analysis_signal','AVVAKTA'),confidence=item.get('confidence','Ej bedömd'),
        financial_rows=financial_rows(item),facts=facts,excerpts=excerpts,
        impact=short(item.get('economic_case') or 'Ingen säker ekonomisk slutsats.',500),
        risk=short(item.get('risk') or 'Kontrollera originalet.',420),
        missing=[short(g,220) for g in item.get('decision_missing',[]) if g],
        risk_v49=item.get('risk_v49'),potential_v48=item.get('potential_v48'),forecast_v50=item.get('forecast_v50'),novelty=short(item.get('decision_novelty'),220),market_context=item.get('market_context') or {},url=item.get('url',''))

def pct(value):
    return f'{value:+.1f} %'.replace('.',',') if number(value) else '–'

def price(value):
    return f'{value:.6f}'.rstrip('0').rstrip('.').replace('.',',')+' kr' if number(value) else '–'

def compact_view(item,observation=None,manual_price=None,manual_reference=None):
    from potential_v48 import view
    v=decision_view(item)
    p=view(item,observation,manual_price,manual_reference)
    rows=[]
    def add(label,value):
        rows.append((label,value))
    overlay=item.get('risk_v49') or {}
    if overlay:
        add('Risknivå',overlay.get('level','Ej bedömd'))
        flags=overlay.get('flags') or []
        if flags:add('Riskflaggor',' · '.join(x['label'] for x in flags[:4]))
        if (overlay.get('financing') or {}).get('unresolved'):add('Emissionsrisk',overlay['financing']['status'])
    forecast50=item.get('forecast_v50') or {}
    if forecast50:
        from forecast_v50 import stamp as forecast_stamp
        now=datetime.now(timezone.utc)
        t=forecast_stamp(forecast50.get('at'))
        valid=t and timedelta(0)<=now-t<=timedelta(minutes=30)
        pred=forecast50.get('prediction') if valid and not overlay.get('forecast_hold') else None
        add('Prognos 5.0',forecast50.get('status','Ej bedömd') if not forecast50.get('prediction') or valid else 'Inaktuell – inväntar ny prognos')
        if pred:
            add('60 min: +2 % i riktningen',sv_number(100*pred['p_up2'],0)+' %')
            add('60 min: −2 % mot riktningen',sv_number(100*pred['p_down2'],0)+' %')
            add('Median maxrörelse (proxy)',pct(pred['mid']))
            add('80 % prognosintervall',pct(pred['low'])+' / '+pct(pred['high']))
            add('Historik / validering',str(pred['n'])+' / '+str(forecast50['validation_n'])+' fall')
            add('Prognos gjord',local_time(forecast50.get('at'))+' · entréproxy, ej livekurs')
    keys=('low','mid','high')
    sc=p.get('scenarios') or {}
    if forecast50:
        # Do not present legacy publication-based scenarios as a competing current entry forecast.
        p=dict(p,scenarios={},targets={},remaining={})
        sc={}
    if all(number(sc.get(k)) for k in keys):
        add('Totalpotential (låg/mitt/hög)', ' / '.join(pct(sc[k]) for k in keys))
        targets=p.get('targets') or {}
        if all(number(targets.get(k)) for k in keys):
            add('Scenarionivåer', ' / '.join(price(targets[k]) for k in keys))
        rem=p.get('remaining') or {}
        if all(number(rem.get(k)) for k in keys):
            add('Kvar i riktningen', ' / '.join(pct(rem[k]) for k in keys))
        else:
            add('Kvar i riktningen','Kurs/referens saknas')
        if number(p.get('threshold_2pct')):
            add('2 % kvar, mittscenario',('≤ ' if p.get('side')=='Positiv' else '≥ ')+price(p['threshold_2pct']))
    elif not forecast50:
        add('Kurspotential',p.get('status') or 'Otillräckligt underlag')
    if p.get('method')=='empirical' and number(p.get('historical_hit_2pct_count')):
        add('Historiska ≥2 % från referens',f"{p['historical_hit_2pct_count']}/{p['n']} (ej efter entré)")
    if number(p.get('opening_gap_pct')):add('Öppningsgap',pct(p['opening_gap_pct']))
    if number(p.get('price')):
        add('Kursunderlag',price(p['price'])+' · '+str(p.get('price_source',''))+(' '+local_time(p['price_time']) if p.get('price_time') else ''))
    if observation and number(observation.get('change_pct')):
        add('Kursreaktion',f"{observation['change_pct']:+.2f} %")
        if number(observation.get('relative_volume')):add('Volym',f"{observation['relative_volume']:.2f}×")
    risk=((v['market_context'].get('research') or {}).get('daily_risk') or {})
    if number(risk.get('atr14_pct')):add('ATR14',sv_number(risk['atr14_pct'])+' %')
    if number(risk.get('median_turnover_sek')):add('Normal dagsomsättning',sv_number(risk['median_turnover_sek']/1e6)+' Mkr')
    method=p.get('method')
    quality=('5.0: nästa 5-minutersstapels öppning efter 1 min reaktionstid; 60 min, ej faktiska avslut' if forecast50 else 'Historiska scenarier · n='+str(p.get('n',0))+' · cirka 20–80 handelsmin' if method=='empirical' else
             'Prognos avstår – riskregel, ej validerad' if method=='risk_hold' else
             'Otillräcklig prognoshistorik')
    return dict(v, key_figures=rows, potential_quality=quality, potential=p,
                impact_short=short(v['impact'],220),risk_short=short(v['risk'],180))

def format_alert(item,observation=None,*,pre_alert=False,followup=False):
    v=compact_view(item,observation)
    side=v['side']
    emoji={'BULL':'🟢','BEAR':'🔴'}.get(side,'🟡')
    mode='MOMENTUM VAKTA' if observation is not None else 'VAKTA'
    if followup:emoji,mode='📊','MOMENTUM UPPFÖLJNING'
    if pre_alert:emoji,mode='🟡','FÖRHANDSVAKTA'
    score=str(v['score'])+'/100' if number(v['score']) else 'Ej bedömd'
    lines=[f"{emoji} {side} – {mode} | {v['company']}",
           f"{score} · {v['kind']} · Underlag: {v['confidence']}",
           'Publicerad: '+local_time(item.get('published'),item.get('publication_precision')=='exact'),
           '',short(v['title'],180),'']
    lines += [k+': '+value for k,value in v['key_figures']]
    lines += [v['potential_quality']]
    if observation is not None:lines+=['Fördröjd kursdata · '+local_time(observation.get('bar_end'))]
    financial=[(k,value) for k,value in v['financial_rows'] if not k.startswith('Valutakurs')]
    if financial:lines+=['','EKONOMI']+[k+': '+value for k,value in financial]
    if v['impact_short']:lines+=['','Påverkan: '+v['impact_short']]
    if v['risk_short'] and v['risk_short']!=v['impact_short']:lines+=['Risk: '+v['risk_short']]
    if followup:lines+=['Uppföljning – inte en ny köpsignal.']
    lines+=['','Scenario, ej kursmål. VAKTA, inte köporder. Kontrollera livekurs/spread.',v['url']]
    message='\n'.join(lines)
    if len(message.encode('utf-16-le'))//2>3900:
        message=message[:3000].rstrip()+'…\n\n'+v['url']
    return message

def momentum_candidate(item, observations, now, *, allow_strong=False):
    score=item.get('news_score')
    side=direction_label(item)
    if not number(score) or not (50<=score<=100 if allow_strong else 50<=score<70) or side not in ('BULL','BEAR'):
        return None
    valid=[]
    for o in observations.values():
        if o.get('status')!='OK' or not number(o.get('change_pct')) or not number(o.get('relative_volume')):continue
        try: end=datetime.fromisoformat(str(o.get('bar_end')).replace('Z','+00:00'))
        except (ValueError,TypeError):continue
        if end.tzinfo is None or not timedelta(0)<=now-end<=timedelta(minutes=25):continue
        if o['relative_volume']<1.5:continue
        if side=='BULL' and o['change_pct']>=1 and o.get('reaction')=='Positiv reaktion':valid.append((end,o))
        if side=='BEAR' and o['change_pct']<=-1 and o.get('reaction')=='Negativ reaktion':valid.append((end,o))
    return max(valid,key=lambda pair:pair[0])[1] if valid else None

def select_visible_news(items,priority,mode):
    if mode=='Alla nyheter':return list(items)
    if mode=='Telegram / starka':return list(priority)
    return [i for i in items if i in priority or i.get('news_score') is None or (number(i.get('news_score')) and i['news_score']>=50)]
