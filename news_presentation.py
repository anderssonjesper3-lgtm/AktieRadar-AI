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
    return dict(day66=item.get("day66"),radar64=item.get("radar64"),zone63=item.get("zone63"),radar62=item.get('radar62'),features_v50=feature_snapshot(item),company=item.get('company','Okänt bolag'),title=short(item.get('title'),300),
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
    """Short news notification. Detailed research stays in the app."""
    from guard_v62 import blocked, limited
    company=short(item.get('company'),48)
    if blocked(item):
        return f'⚠️ {company} · RÄTTELSE\nFinansiering · Avvakta'
    side=direction_label(item)
    emoji={'BULL':'🟢','BEAR':'🔴'}.get(side,'🟡')
    mode='VAKTA' if observation is None else 'MOMENTUM'
    risk=item.get('risk_v49') or {}
    held=risk.get('forecast_hold') or risk.get('level') in ('Hög','Mycket hög')
    if pre_alert:
        emoji,mode=('🚀','EXPLOSIV NYHET') if item.get('watch62') else ('🟡','BEVAKA')
    if limited(item):emoji,mode='🟡','LÅG PRIORITET'
    if held:emoji,mode='⚠️','HÖG RISK'
    if followup:emoji,mode='📊','UPPFÖLJNING'
    lines=[f'{emoji} {company} · {side} · {mode}']
    radar=item.get('radar64') or item.get('radar62') or {}
    def points(x):
        return f'{x:g}' if number(x) else '–'
    from radar_v64 import current_score
    score=points(current_score(item))
    if score!='–':score+='/100'
    scores='Nyhet '+score
    if side=='BULL':
        entry=(item.get('forecast_v59') or {}).get('first60') or {}
        priority=radar.get('entry')
        if not item.get('radar64') and not number(priority):priority=entry.get('priority')
        scores+=' · Explosivitet '+points(radar.get('burst'))+' · Entré '+points(None if held or entry.get('hold') else priority)
    lines.append(scores)
    level=risk.get('level') or 'Ej bedömd'
    lines.append('Bolagsrisk '+level)
    if risk.get('flags'):
        lines.append('⚠️ '+short(risk['flags'][0].get('label'),54))
    if followup and limited(item):lines.append('⚠️ Låg intradagsprioritet')
    reaction=reaction_details(item,datetime.now(timezone.utc),observation)
    if held or reaction['risk_reference']:
        lines.append('⚠️ Prognos spärrad')
    elif observation is None:
        total=reaction['total']
        lines.append('Potential idag '+(total if '%' in total else '–'))
    else:
        obs=observation
        change=obs.get('change_pct')
        label='Sedan upptäckt' if obs.get('baseline_type')=='detection' else 'Sedan nyhet'
        if number(change):lines.append(label+f' {change:+.2f} %'.replace('.',','))
        quote=local_time(obs.get('bar_end'))
        if number(obs.get('close')):quote+=' · '+price(round(obs['close'],4))
        lines.append('Fördröjd kursdata · '+quote)
        if number(obs.get('relative_volume')):lines.append('Volym '+sv_number(obs['relative_volume'])+'×')
        if reaction['has_remaining']:lines.append('Potential kvar från fördröjd kurs · '+reaction['remaining'])
        elif item.get('radar64') and side=='BULL':lines.append('Potential kvar från fördröjd kurs · Okänd')
    if not followup:
        published=local_time(item.get('published'),item.get('publication_precision')=='exact')
        detail=short(item.get('news_type') or 'Nyhet',32)+' · '+published
        metrics=item.get('decision_metrics') or {}
        if item.get('news_type')=='Order' and number(metrics.get('amount')) and metrics.get('currency'):
            amount=metrics['amount']
            value=sv_number(amount/1e6)+' M' if amount>=1e6 else sv_number(amount,0)+' '
            detail='Order '+value+short(metrics['currency'],5)+' · '+published
        lines.append(detail)
        if item.get('title'):lines.append(short(item['title'],98))
    z=item.get('zone63') or {}
    if followup and observation is not None:
        lines=[lines[0],f'Poäng {score} · Bolagsrisk {level}']+[x for x in lines[1:] if x.startswith(('⚠️','Sedan ','Fördröjd','Volym ','Potential kvar'))]
    if z and not followup and observation is None:
        from zone_v63 import zone_line,window,MISSING_RISK
        from zone_ui_v63 import quote_line
        move='–' if held or reaction['risk_reference'] else pct(z['peak_pct']) if z.get('high') else total if '%' in total else '–'
        metric='Historisk mediantopp' if side=='BULL' and not z.get('high') and move!='–' else 'Potential'
        if z.get('reason')!=MISSING_RISK or held or side!='BULL':
            detail+=f' · Risk {level}'
        lines=[lines[0],f'Poäng {score} · {metric} {move}',detail]
        r=item.get('radar64') or {}
        if side=='BULL' and r.get('route') in ('Stark','Explosiv'):
            badge='🚀 EXPLOSIV · BEVAKA' if r['route']=='Explosiv' else '🟢 STARK'
            lines=[company+' · '+badge,
                   f"Poäng {r['score']}/100 · Explosivitet {r['burst']} · Entré {points(r.get('entry'))}",
                   'Potential kvar från aktuell kurs · Okänd',f'{detail.split(" · Risk ")[0]} · Bolagsrisk {level}']
        initial=item.get('day66')
        if initial and not held and side=='BULL' and not reaction['risk_reference'] and initial['n']>=3:
            lines=[s for s in lines if not s.startswith('Kvar från') and not s.startswith('Potential kvar')]
            lines.insert(2,'6.6 test från före nyheten · '+str(initial['n'])+' fall'+(' · grov' if initial['broad'] else ''))
            lines.insert(3,'Stängning '+pct(initial['close'][1])+' · Dagstopp '+pct(initial['peak']))
        if held:lines.append('⚠️ Prognos spärrad')
        elif side=='BULL':
            if z.get('high'):
                lines.extend(['Testzon '+zone_line(z)+' · '+window(z),
                              'Mål '+price(z['target'])+' · '+z['scope']+' n='+str(z['n'])])
            else:
                lines.append('Ingen entrézon · '+('För liten marginal' if zone_line(z)=='Ingen marginal' else zone_line(z)))
        quote=quote_line(z)
        if quote:lines.append(' · '.join(quote))
        if risk.get('flags'):lines.append('⚠️ '+short(risk['flags'][0].get('label'),48))
    if followup and observation and item.get('radar64') and side=='BULL' and not held and not reaction['risk_reference']:
        from day_v65 import telegram
        try:forecast_lines=telegram(item,observation,datetime.now(timezone.utc))
        except (ValueError,TypeError,KeyError,ArithmeticError):forecast_lines=[]
        lines=[s for s in lines if not s.startswith('Potential kvar')]
        lines.extend(forecast_lines or ['Potential kvar från fördröjd kurs · Okänd'])
    url=item.get('url') or ''
    if url.startswith(('https://','http://')) and len(url)<=1200 and not any(c.isspace() for c in url):
        lines.append(url)
    return '\n'.join(lines)


def momentum_candidate(item, observations, now, *, allow_strong=False):
    from radar_v64 import current_score
    score=current_score(item)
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
