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
    facts=[short(f,320) for f in (item.get('decision_facts') or [item.get('summary_sv') or item.get('title')]) if f]
    excerpts=[short(e,420) for e in item.get('decision_evidence',[]) if e]
    return dict(company=item.get('company','Okänt bolag'),title=short(item.get('title'),300),
        side=direction_label(item),score=item.get('news_score'),kind=item.get('news_type') or 'Nyhet',
        signal=item.get('analysis_signal','AVVAKTA'),confidence=item.get('confidence','Ej bedömd'),
        financial_rows=financial_rows(item),facts=facts,excerpts=excerpts,
        impact=short(item.get('economic_case') or 'Ingen säker ekonomisk slutsats.',500),
        risk=short(item.get('risk') or 'Kontrollera originalet.',420),
        missing=[short(g,220) for g in item.get('decision_missing',[]) if g],
        potential_v48=item.get('potential_v48'),novelty=short(item.get('decision_novelty'),220),market_context=item.get('market_context') or {},url=item.get('url',''))

def format_alert(item,observation=None,*,pre_alert=False,followup=False):
    v=decision_view(item)
    side=v['side']
    emoji={'BULL':'🟢','BEAR':'🔴'}.get(side,'🟡')
    mode='MOMENTUM VAKTA' if observation is not None else 'VAKTA'
    if followup:
        emoji,mode='📊','MOMENTUM UPPFÖLJNING'
    if pre_alert:
        emoji,mode='🟡','FÖRHANDSVAKTA'
    score=str(v['score'])+'/100' if number(v['score']) else 'Ej bedömd'
    lines=[f"{emoji} {side} – {mode} | {v['company']}",
           f"Poäng: {score} · {v['kind']} · Underlag: {v['confidence']}",
           f"Publicerad: {local_time(item.get('published'),item.get('publication_precision')=='exact')}",
           '',v['title']]
    from potential_v48 import lines as potential_lines
    lines+=['']+potential_lines(item,observation)
    research=v['market_context'].get('research') or {}
    if research:
        lines+=[('4.3: ' if v['market_context'].get('version')=='4.3' else '4.3 TEST: ')+short(research.get('novelty'),100)]
        expectation=research.get('expectation',{})
        if 'volume_5d_ratio' in expectation:
            lines+=[f"Före nyheten: {expectation['label']} · volym 1d {expectation['volume_1d_ratio']:.1f}× / 5d {expectation['volume_5d_ratio']:.1f}× normal"]
        acceleration=research.get('acceleration',{})
        if acceleration:
            lines+=[f"Mot föregående jämförbara order: {acceleration['change_pct']:+.1f} %"]
        if research.get('cash_timing')!='Ej fastställt':lines+=[research['cash_timing']]
        reaction=research.get('reaction',{})
        if reaction.get('n',0)>=3:lines+=[f"Historisk reaktion: {reaction['label']} (n={reaction['n']})"]
        daily=research.get('daily_risk',{})
        if daily:lines+=[f"Normal dagsomsättning (estimat): {sv_number(daily['median_turnover_sek']/1e6)} Mkr · ATR {daily['atr14_pct']:.1f} %"]
    lines+=['','VIKTIGASTE FAKTA']
    lines+=['• '+f for f in v['facts'][:4]]
    if v['financial_rows']:
        lines+=['','EKONOMISK STORLEK']+[f'{k}: {value}' for k,value in v['financial_rows'][:7]]
    if v['excerpts']:
        lines+=['','UR ORIGINALTEXTEN','”'+v['excerpts'][0]+'”']
    lines+=['','BOLAGSPÅVERKAN',v['impact'],'','RISK / MOTARGUMENT',v['risk']]
    if v['missing']:lines+=['Att kontrollera: '+v['missing'][0]]
    if item.get('catalyst_bonus',0):
        lines+=['',f"Nyhetsgrund: {item['base_news_score']}/100 · Kommersiell trigger: +{item['catalyst_bonus']} (ej momentum)"]
    context=v['market_context']
    if context:
        lines+=['','HISTORISK KONTEXT (aktiv 4.3)' if context.get('version')=='4.3' else 'HISTORISK KONTEXT (test, påverkar inte poängen)']
        returns=context.get('returns',{})
        if returns:
            lines+=['Stängningskurser t.o.m. '+context['price_asof']+': '+ ' · '.join(f"{n}d {returns[n]:+.1f} %" for n in ('1','5','20') if n in returns)]
        else:lines+=['Historiska kursdata saknas/är inaktuella.']
        lines+=['• '+short(note,160) for note in context.get('notes',[])[:3]]
        if context.get('similar_events'):
            lines+=['Tidigare: '+short(context['similar_events'][0]['title'],150)]
        if context.get('adjustment') is not None:
            lines+=[f"Poängjustering 4.3: {context['applied_adjustment']:+g}" if context.get('version')=='4.3' and context.get('applied_adjustment') is not None else f"Testjustering: {context['adjustment']:+d} (ej aktiv)"]
        lines+=['Förväntningar är en hypotes, inte verifierad konsensus.']
    if pre_alert:
        lines+=['','Direkt nyhetsnotis: momentum krävs inte. Bedöm kurs, spread och orderdjup. En separat uppföljning kan följa.']
    if followup:
        lines+=['','Uppföljning av tidigare nyhetsnotis – inte en ny köpsignal. Kursrörelsen kan redan ha skett.']
    if observation is not None:
        lines+=['',f"Kursreaktion: {observation['change_pct']:+.2f} % · Volym: {observation['relative_volume']:.2f}×",
                'Stapelslut: '+local_time(observation.get('bar_end'))+' · Fördröjd kursdata']
    lines+=['','Kontrollera aktuell kurs och spread i Avanza. VAKTA, inte köporder.',v['url']]
    # Keep below Telegram's 4096-character limit even with supplementary emoji.
    message='\n'.join(lines)
    if len(message.encode('utf-16-le'))//2>3900:
        tail='\n\nOriginal: '+v['url']
        message=message[:3000].rstrip()+'…'+tail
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
