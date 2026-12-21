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
    return dict(radar62=item.get('radar62'),features_v50=feature_snapshot(item),company=item.get('company','Okänt bolag'),title=short(item.get('title'),300),
        side=direction_label(item),score=item.get('news_score'),kind=item.get('news_type') or 'Nyhet',
        signal=item.get('analysis_signal','AVVAKTA'),confidence=item.get('confidence','Ej bedömd'),
        financial_rows=financial_rows(item),facts=facts,excerpts=excerpts,
        impact=short(item.get('economic_case') or 'Ingen säker ekonomisk slutsats.',500),
        risk=short(item.get('risk') or 'Kontrollera originalet.',420),
        missing=[short(g,220) for g in item.get('decision_missing',[]) if g],
        risk_v49=item.get('risk_v49'),potential_v48=item.get('potential_v48'),forecast_v50=item.get('forecast_v50'),forecast_v54=item.get('forecast_v54'),forecast_v55=item.get('forecast_v55'),forecast_v56=item.get('forecast_v56'),forecast_update_v56=item.get('forecast_update_v56'),reaction_v57=item.get('reaction_v57'),reaction_update_v57=item.get('reaction_update_v57'),forecast_v59=item.get('forecast_v59'),forecast_update_v59=item.get('forecast_update_v59'),novelty=short(item.get('decision_novelty'),220),market_context=item.get('market_context') or {},url=item.get('url',''))

def pct(value):
    return f'{value:+.1f} %'.replace('.',',') if number(value) else '–'

def price(value):
    return f'{value:.6f}'.rstrip('0').rstrip('.').replace('.',',')+' kr' if number(value) else '–'

def reaction_details(item,now,observation=None):
    """Same compact values on every Telegram and app card; no network calls."""
    try:
        from reaction_v57 import view
        r=view(item,now,observation)
    except Exception:
        r={'status':'Reaktionsprognos saknas','total':None,'remaining':None}
    total=r.get('total') or {}; rest=r.get('remaining') or {}
    def share(value):
        return sv_number(100*value,0)+' %' if number(value) else 'Otillräckligt underlag'
    def movement(value):
        return pct(value) if number(value) else 'Otillräckligt underlag'
    def minutes(value):
        return f'ca {value:g} min' if number(value) else 'Otillräckligt underlag'
    totals=movement(total.get('potential'))
    remaining=movement(rest.get('potential')) if rest else r.get('remaining_status','Inväntar verifierad kursdata')
    risk_obj=rest or total
    risk=movement(risk_obj.get('adverse_p90'))
    rows=[]
    if r.get('risk_reference'):rows.append(('Prognosbegränsning','Hög risk – historisk jämförelse, inte aktuell intradagsprognos'))
    if r.get('segment'):rows.append(('Bevakat segment',r['segment']))
    if total:
        rows+=[('Typiskt kurstopp',minutes(total.get('peak_minutes'))),
               ('Reaktionsprofil',total.get('profile') or 'Otillräckligt underlag'),
               ('Median vid stängning från nyhetsreferens',movement(total.get('expected_close'))),
               ('Uthållighet till stängning · historisk andel',share(total.get('sustained_rate'))),
               ('Total potential · historiskt 10–90 %', ' / '.join(pct(x) for x in total.get('range',[]))),
               ('Underlag',f"{total.get('scope')} · n={total.get('n')} · effektivt n={total.get('effective_n')} · samma segment n={total.get('same_segment_n')} · {total.get('quality')}")]
    else:rows.append(('Underlag',r.get('status','Otillräckligt underlag')))
    if rest:
        rows+=[('Kvarstående ≥2 % före motrörelse · historisk andel',share(rest.get('hit_first_rate'))),
               ('Kvarstående uthållighet · historisk andel',share(rest.get('sustained_rate'))),
               ('Kursreferens',local_time(r.get('quote_asof'))+' · observerad, ej livekurs'),
               ('Dynamiskt underlag',f"{rest.get('scope')} · n={rest.get('n')} · effektivt n={rest.get('effective_n')}")]
    return dict(total=totals,remaining=remaining,risk=risk,risk_label='Risk: historisk 90:e percentil motrörelse från observation' if rest else 'Risk: historisk 90:e percentil motrörelse före nyheten som referens',
                has_remaining=bool(rest),risk_reference=bool(r.get('risk_reference')),rows=rows,status=r.get('status'),retrospective=r.get('retrospective',False),
                explanation='Maximal rörelse i signalriktning under nyhetens handelssession; förhandsnyhet från föregående stängning. Uthållighet = ≥2 % vid stängning och minst halva kurstoppen kvar. Riskmåttet är en historisk motrörelsepercentil, inte en gräns. Historisk andel, ej validerad sannolikhet.')

def compact_view(item,observation=None,manual_price=None,manual_reference=None,now=None):
    """Single current forecast contract; legacy potential remains archival."""
    from forecast_v50 import stamp as forecast_stamp
    v=decision_view(item)
    now=now or datetime.now(timezone.utc)
    overlay=item.get('risk_v49') or {}
    f=item.get('forecast_v50') or {}
    current=f.get('version')=='5.0'
    t=forecast_stamp(f.get('at'))
    fresh=bool(t and timedelta(0)<=now-t<=timedelta(minutes=30))
    quote=forecast_stamp(f.get('quote_asof'))
    if f.get('phase')=='update':
        fresh=fresh and bool(quote and timedelta(0)<=now-quote<=timedelta(minutes=30))
    pred=f.get('prediction') if current and fresh and not overlay.get('forecast_hold') and f.get('status')=='Historiskt validerad modell (stapelproxy)' else None
    if not isinstance(pred,dict) or not all(number(pred.get(k)) for k in ('p_up2','p_down2','mid','low','high','n')) or not number(f.get('validation_n')):
        pred=None
    status=('Äldre analys – ingen aktuell 5.0-prognos' if not current else
            'Avstår – hög identifierad risk' if overlay.get('forecast_hold') else
            'Inaktuell – inväntar ny prognos' if f.get('prediction') and not fresh else
            f.get('status','Otillräckligt historiskt underlag'))
    if not pred and status=='Historiskt validerad modell (stapelproxy)':status='Prognosunderlag saknas'
    risk_rows=[('Risknivå',overlay.get('level','Ej bedömd'))]
    flags=overlay.get('flags') or []
    if flags:risk_rows.append(('Riskflaggor',' · '.join(x['label'] for x in flags[:3])))
    market_rows=[]
    if observation and number(observation.get('change_pct')):
        market_rows.append(('Kursreaktion',f"{observation['change_pct']:+.2f} %"))
        if number(observation.get('relative_volume')):market_rows.append(('Relativ volym',f"{observation['relative_volume']:.2f}×"))
        if number(observation.get('close')):market_rows.append(('Senast observerad kurs',price(observation['close'])))
        if observation.get('bar_end'):market_rows.append(('Kursdata',local_time(observation['bar_end'])+' · Fördröjd kursdata'))
        if number(observation.get('opening_price')) and number(observation.get('baseline_close')) and observation['baseline_close']>0:
            market_rows.append(('Öppningsgap',pct(100*(observation['opening_price']/observation['baseline_close']-1))))
    r=(v['market_context'].get('research') or {})
    daily=r.get('daily_risk') or {}; returns=v['market_context'].get('returns') or {}
    if number(returns.get('1')):market_rows.append(('Föregående handelsdag',pct(returns['1'])))
    if number(daily.get('atr14_pct')):market_rows.append(('ATR14',sv_number(daily['atr14_pct'])+' %'))
    if number(daily.get('median_turnover_sek')):market_rows.append(('Normal dagsomsättning (est.)',sv_number(daily['median_turnover_sek']/1e6)+' Mkr'))
    if not market_rows:market_rows=[('Kursdata','Saknas')]
    forecast_rows=[]
    if pred:
        bear=v['side']=='BEAR'
        forecast_rows=[('Chans att nå '+('−2 %' if bear else '+2 %'),sv_number(100*pred['p_up2'],0)+' %'),
            ('Risk att nå '+('+2 %' if bear else '−2 %'),sv_number(100*pred['p_down2'],0)+' %'),
            ('Median maximal '+('nedgång' if bear else 'uppgång'),pct(-pred['mid'] if bear else pred['mid'])),
            ('Historiskt 10–90 %-intervall',pct(-pred['high'] if bear else pred['low'])+' / '+pct(-pred['low'] if bear else pred['high'])),
            ('Historik / validering',str(pred['n'])+' / '+str(f['validation_n'])+' fall'),
            ('Prognostid',local_time(f['at'])+' · 60 min')]
    elif number(f.get('n')):forecast_rows=[('Historiskt underlag',str(f['n'])+' fall')]
    from forecast_v54 import rows as horizon_rows, exit_context
    multi=horizon_rows(item,now,pred)
    from forecast_v55 import view as history_view
    from forecast_v56 import view as individual_view
    return dict(v,reaction_details=reaction_details(item,now,observation),individual_v56=individual_view(item,now,observation),history_v55=history_view(item,now),multi_horizon=multi,exit_context=exit_context(item,observation,now),forecast_status=status,forecast_rows=forecast_rows,risk_rows=risk_rows,market_rows=market_rows,
                forecast_prediction=pred,forecast_phase=f.get('phase'),
                key_figures=risk_rows+[('Prognos 5.0',status)]+forecast_rows+market_rows,
                potential_quality='60 handelsminuter · hypotetisk entréproxy, ej livekurs',
                potential={},impact_short=short(v['impact'],220),risk_short=short(v['risk'],180))

def format_alert(item,observation=None,*,pre_alert=False,followup=False):
    v=compact_view(item,observation)
    side=v['side']
    emoji={'BULL':'🟢','BEAR':'🔴'}.get(side,'🟡')
    mode='MOMENTUM VAKTA' if observation is not None else 'VAKTA'
    if followup:emoji,mode='📊','MOMENTUM UPPFÖLJNING'
    if pre_alert:emoji,mode='🟡','FÖRHANDSVAKTA'
    if pre_alert and item.get('watch62'):emoji,mode='🚀','EXPLOSIV NYHET · BEVAKA'
    from guard_v62 import limited, trade_risk
    if limited(item) and not followup:
        emoji,mode='🟡','LÅG PRIORITET'
    score=str(v['score'])+'/100' if number(v['score']) else 'Ej bedömd'
    lines=[f"{emoji} {side} – {mode} | {v['company']}",
           f"Nyhet: {score} · Bolagsrisk: {v['risk_rows'][0][1]}",
           f"{v['kind']} · {v['confidence']} underlag · {local_time(item.get('published'),item.get('publication_precision')=='exact')}",
           short(v['title'],180),'',
           'PROGNOS 5.0 · 60 MIN',v['forecast_status']]
    from segment_v58 import rows as segment_rows
    profile_rows=segment_rows(item)
    history=v['history_v55']
    individual=v['individual_v56'];main=individual['main']
    reaction=v['reaction_details']
    lines=lines[:-2]+['KURSPROGNOS 5.7 · intradag',reaction['status'] or 'Preliminärt underlag',
        ('Total kurspotential · historisk referens: ' if reaction['risk_reference'] else 'Total kurspotential: ')+reaction['total'],
        'Kvar vid observation: '+reaction['remaining'],
        reaction['risk_label']+': '+reaction['risk']]
    if profile_rows:lines[3:3]=[k+': '+value for k,value in profile_rows]
    from forecast_v59 import lines as lines59
    extra=lines59(item.get('forecast_update_v59') if observation is not None and item.get('forecast_update_v59') else item.get('forecast_v59'))
    if observation is None and (item.get('forecast_v59') or {}).get('first60'):
        from first_alert_v60 import lines as first_lines
        extra=first_lines(item['forecast_v59'])+[row for row in extra if row[0] in ('Rapportförväntan','Bolagshistorik')]
    if extra:lines[3:3]=[k+': '+value for k,value in extra]
    if item.get('radar62') and side=='BULL' and not followup:
        from catalyst_v62 import lines as catalyst_lines
        lines[3:3]=[k+': '+value for k,value in catalyst_lines(item['radar62'])]
    lines.insert(2, 'Affärsrisk: '+trade_risk(item))
    lines.extend(k+': '+value for k,value in reaction['rows'])
    if reaction['retrospective']:lines.append('5.7 räknad i efterhand med tidigare utfall.')
    lines+=['Uthållighet: ≥2 % vid stängning och ≥halva toppen kvar. Ej livevaliderad.','',
            'KURSPROGNOS 5.6 · individuell uppskattning',individual['status']]
    if main:
        lines.append(f"Huvudhorisont {main['label']}: {main['value']} · intervall {main['interval']} · n_eff={main['effective_n']}")
        lines.append(f"{main['quality']} · samma nyhetstyp n={main['same_type_n']} · invägt: {main['used_text']}")
        if individual.get('conflict'):lines.append('Modellens uppskattning går emot nyhetens signalriktning.')
        for h in individual['rows']:
            lines.append(f"{h['label']}: {h['value']} · intervall {h['interval']} · n={h['n']}"+(' · momentum' if h['phase']=='momentum' else ''))
        lines.append('Modell från historiska jämförelser; ej livevaliderad. Dagar: nästa handelsdags öppning; minuter: nästa 5-minutersstapel.')
    if individual.get('momentum_status'):lines.append(individual['momentum_status'])
    if individual.get('retrospective'):lines.append('Individuell uppskattning beräknad i efterhand.')
    lines+=['','HISTORISK REFERENS 5.5 · median vid periodslut']
    best=history['best']
    if best:lines.append(f"Trolig historisk nivå: {best['close_text']} · {best['label']} (n={best['n']}, ej validerad)")
    else:lines.append(history['status'])
    for h in (history['rows'] if not main else [h for h in history['rows'] if h['horizon']==main['horizon']]):
        lines.append(f"{h['label']}: {h['close_text']} · {h['direction_text']} i signalriktning · n={h['n']}" + (' · bred referens' if h.get('scope')=='broad_reference' else ''))
        if h['market_median'] is not None:lines.append(f"  Indexjusterat {h['market_text']} · max {h['max_text']} · motrörelse {h['adverse_text']}")
        lines.append(f"  Intervall {h['interval']} · slut ≥2 % i signalriktning {h['hit2_text']}")
    if history['rows']:
        if history.get('retrospective'):lines.append('Historisk referens beräknad i efterhand; utfall före publicering.')
        if any(h.get('scope')=='broad_reference' for h in history['rows']):lines.append('Bred referens: olika nyhetstyper, ej specifik prognos.')
        if any('ej poängkalibrerad' in h['method'] for h in history['rows']):lines.append('Ej poängkalibrerat där poänghistorik saknas.')
        lines+=['Historisk jämförelse, ej validerad. Dagar: nästa handelsdags öppning; minuter: nästa 5-minutersstapel efter upptäckt.']
    if not history['rows'] and not item.get('forecast_v54'):lines += [v['forecast_status']]+[k+': '+value for k,value in v['forecast_rows']]
    for h in v['multi_horizon']:
        if h.get('source') in ('5.3','5.0 reserv') and 'potential' in h:
            lines.append(f"{h['label']} separat modell: {h['potential']} max · slut {h['close']} · {h['status']}")
    lines += ['','MARKNAD']+[k+': '+value for k,value in v['market_rows']]
    financial=[(k,value) for k,value in v['financial_rows'] if not k.startswith('Valutakurs')]
    if financial:lines+=['','EKONOMI']+[k+': '+value for k,value in financial]
    if v['impact_short']:lines+=['','Påverkan: '+v['impact_short']]
    if len(v['risk_rows'])>1:lines+=['Riskflaggor: '+v['risk_rows'][1][1]]
    if v['risk_short'] and v['risk_short']!=v['impact_short']:lines+=['Risk: '+v['risk_short']]
    if followup:lines+=['Uppföljning – inte en ny köpsignal.']
    lines+=['','Entréproxy, inte köporder. Kontrollera livekurs/spread.',v['url']]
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
