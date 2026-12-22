"""Small public summary. Audit and model detail are opt-in."""
from statistics import mean
from zone_v63 import stamp, MISSING_RISK, excluded, zone_line, window, num
from news_presentation import price,pct,number,short,local_time
from guard_v62 import limited


def frozen(row):
    return row['sends'][0][1].get('view') or {}


def zone_for(row):
    item=row['item']
    if frozen(row).get('side')=='BEAR':return {}
    if frozen(row).get('radar64'):item=dict(item,radar64=frozen(row)['radar64'])
    z=frozen(row).get('zone63') or {}
    if z:
        reason=excluded(item)
        if frozen(row).get('side')!='BULL':return dict(reason='Ingen lång zon')
        if reason==MISSING_RISK or (not reason and z.get('reason')=='Risk ej godkänd' and (frozen(row).get('risk_v49') or {}).get('level')=='Otillräckligt underlag'):
            return dict(reason=MISSING_RISK, **{k:z[k] for k in ('ref','ref_at','daily') if k in z})
        if reason:return dict(reason=reason)
    if z.get('wait') and not z.get('ref') and row.get('verified_before'):
        from zone_v63 import bind
        ref=row['verified_before']
        return bind(dict(z,**ref),ref['ref'])
    return z


def refresh_reference(row,now,fetch):
    """Only price an existing frozen profile. Never rewrite a sent notification."""
    from zone_v63 import ref_before, symbol
    z=zone_for(row)
    item=row['item']
    pub=stamp(item.get('published'))
    ticker=z.get('ticker') or symbol(item)
    if (not z.get('wait') or z.get('ref') or not ticker or not pub
            or item.get('publication_precision')!='exact' or not pub<=stamp(now)<stamp(z['end'])):
        return
    try:
        ref=ref_before(pub,fetch(ticker),1)
    except Exception:
        return
    if ref:row['verified_before']=ref


def entry_lines(row,now):
    from manual_v62 import reference
    v=frozen(row)
    z=zone_for(row)
    saved=v.get('zone63') or {}
    quote=row.get('verified_before') or saved.get('quote_before') or saved
    lines=[]
    if quote.get('ref'):
        label='Före nyheten' if z.get('ref') else 'Före nyheten · fördröjd'
        lines.append((label,ref_label(quote)))
    else:
        base=reference(row,stamp(now))
        lines.append(('Före nyheten',price(base)+' · i efterhand' if base else 'Kurs saknas'))
    if v.get('side')!='BULL':return lines
    if z.get('high'):
        closed=stamp(now)>=stamp(z['end'])
        label='Stängd testzon' if closed else 'Testzon för ingång'
        lines.append((label+' · '+window(z),zone_line(z)))
        if not closed:
            digits=2 if z['ref']>=10 else 4 if z['ref']>=.1 else 6
            lines.append(('Mitt i spannet',price(round((z['low']+z['high'])/2,digits))))
            lines.append(('Modellmål',price(z['target'])))
    else:
        reason=z.get('reason') or 'Ingen zon vid notis'
        if z.get('wait') and stamp(now)>=stamp(z['end']):reason='Tidsfönster stängt'
        lines.append(('Inget entréspann','För liten marginal' if reason=='Ingen marginal' else reason))
    return lines


def ref_label(z):
    if not z.get('ref'):return '–'
    at=z.get('ref_at')
    when=('stängning '+at[5:]) if z.get('daily') else local_time(at)
    return price(z['ref'])+' · '+when


def quote_line(z):
    quote=z.get('quote_before',z)
    if quote.get('ref'):
        return ('Före nyheten' if quote.get('daily') else 'Fördröjd kurs',ref_label(quote))
    if 'quote_before' in z:return ('Före nyheten','Kurs saknas')
    return None


def potential(view):
    if (view.get('risk_v49') or {}).get('forecast_hold'):return '–'
    r=view.get('reaction_v57') or {}
    if r.get('risk_reference'):return '–'
    return pct((r.get('total') or {}).get('potential'))


def brief(row,now):
    from signal_panel_v51 import esc, tile, line, GREEN, RED, YELLOW, WHITE, safe_url
    item=row['item']
    v=frozen(row)
    risk=item.get('risk_v49') or v.get('risk_v49') or {}
    side=v.get('side') or '–'
    held=risk.get('forecast_hold') or risk.get('level') in ('Hög','Mycket hög')
    z=zone_for(row)
    late=bool(z.get('wait') and z.get('end') and stamp(now)>=stamp(z['end']))
    accent=RED if held or side=='BEAR' else YELLOW if limited(item) or not z.get('high') or late else GREEN
    radar=(v.get('radar64') or {}) if side=='BULL' else {}
    score=radar.get('score',v.get('score'))
    if radar:
        side_label='Explosiv · bevaka' if radar['route']=='Explosiv' else 'Stark'
        if radar['route']=='Explosiv' and not held:accent=YELLOW
    else:side_label=side
    points=f'{score:g}/100' if number(score) else '–'
    move='–' if held else pct(z['peak_pct']) if z.get('high') else potential(v)
    label='Låg prioritet' if limited(item) else 'Risk '+str(risk.get('level','–'))
    sent=stamp(row['first_sent']).strftime('%H:%M')
    title=short(item.get('title'),90)
    heading=f'<div class="radar-head"><strong>{esc(side_label)} · {sent}</strong><span>{esc(label)}</span></div>'
    heading+=f'<div class="radar-company">{esc(item.get("company"))}</div><div class="radar-title">{esc(title)}</div>'
    metric='Historisk mediantopp' if side=='BULL' and not z.get('high') and move!='–' else 'Potential vid notis'
    if radar:
        from signal_data_v51 import observed
        from reaction_v57 import view
        obs=observed(row.get('entry') or {},now)
        metric,move='Potential kvar från aktuell kurs','Okänd'
        if obs and not held and item.get('direction')=='Positiv':
            updated=view(item,now,obs)
            remaining=(updated.get('remaining') or {}).get('potential')
            at=stamp(updated.get('quote_asof'))
            if num(remaining) and at and at==stamp(obs.get('bar_end')) and number(obs.get('close')):
                metric='Potential kvar från '+at.strftime('%H:%M')+' · fördröjd'
                move=pct(remaining)
                heading+=line('Kurs kl. '+at.strftime('%H:%M'),price(round(obs['close'],4)))
    heading+='<div class="radar-grid">'+tile('Poäng',points,WHITE)+tile(metric,move,WHITE)+'</div>'
    if radar:
        entry=radar.get('entry')
        heading+=line('Explosivitet · Entré',str(radar['burst'])+' / 100 · '+(str(entry)+' / 100' if number(entry) else '–'))
    for name,value in entry_lines(row,now):heading+=line(name,value)
    if held:heading+=line('⚠ Risk','Prognos spärrad')
    if z.get('high'):
        heading+=f'<div class="radar-small">{esc(z["scope"])} · {z["n"]} fall</div>'
    if risk.get('flags'):heading+=line('⚠',short(risk['flags'][0]['label'],58))
    url=safe_url(item.get('url'))
    if url:heading+=f'<a class="radar-source" href="{esc(url)}" target="_blank" rel="noopener noreferrer">Originalnyhet ↗</a>'
    return f'<article class="radar-card" style="--accent:{accent}">{heading}</article>'


def details(row):
    import streamlit as st
    if frozen(row).get('side')=='BEAR':return {}
    r=frozen(row).get('radar64') or {}
    if r:
        total=(frozen(row).get('reaction_v57') or {}).get('total') or {}
        if number(total.get('potential')):
            st.caption('Historisk mediantopp från nyhetsreferensen · '+pct(total['potential'])+
                       ' · '+str(total.get('n','–'))+' jämförelsefall. Siffran säger inget om hur mycket som återstår från dagens kurs.')
        trace=(row.get('entry') or {}).get('alert_minutes') or {}
        for k,name in [('before','Före nyheten'),('complete','Sista hela minut före Telegram'),('during','Telegramminutens slut'),('next','Följande minuts slut')]:
            if k in trace:
                obs=trace[k]
                st.caption(name+' · '+local_time(obs['end'])+' · '+price(round(obs['price'],4)))
        st.caption('6.4 · Grundpoäng '+str(frozen(row).get('score'))+' · viktad poäng '+str(r['score']))
        for reason,n in r['penalties'].items():st.caption(f'{reason} −{n}')
    z=frozen(row).get('zone63') or {}
    if not z:return

    if z.get('n') is not None:
        st.write(f"{z.get('scope','Historik')} · {z['n']} fall · {z.get('own',0)} med samma bolag och typ")
    if z.get('own_n'):
        t=z.get('own_time')
        st.caption(f"Egen historik · {z['own_n']} fall · mediantopp {pct(z['own_peak'])}"+
                   (f" efter {t:g} min" if num(t) else ''))
    if z.get('wait'):
        st.caption('Testzon från historiska kvartiler. Övre gränsen begränsas av medianen vid stängning efter antagen kostnad 0,30 %. Målet är historisk mediantopp från jämförelsetiden. Ingen validerad köpsignal.')
        st.write(f"Jämförelse efter {z['wait']} min · median motrörelse {pct(-z['adverse'])}")
        if num(z.get('peak_minutes')):st.write(f"Mediantid till topp {z['peak_minutes']:g} min")
        if num(z.get('pullback')):st.write(f"Rekyl 30 min {pct(-z['pullback'])} · återtog toppen {z['recovered']:.0%}")


def results():
    import streamlit as st
    from entry_view_v61 import ledger
    data,_=ledger()
    rows=list((data.get('zones63') or {}).values())
    st.subheader('Entrézoner 6.3')
    if not rows:
        st.caption('Väntar på första hela handelsdagen med testzoner.')
        return
    fills=[r for r in rows if r['entered']]
    hits=sum(r['hit'] for r in fills)
    missed=sum(not r['entered'] and r['target_seen'] for r in rows)
    st.write(f"{len(rows)} zoner · {len(fills)} möjliga entréer · {hits} nådde målet efter entré")
    st.write(f"Missade måluppgångar {missed}")
    st.write('Snitt till stängning · zon '+pct(mean(r.get('net',0) for r in rows))+
             ' · direkt '+pct(mean(r['direct'] for r in rows)))
    st.caption('Första handlade minutens öppningspris efter Telegram respektive i zonen. Utebliven entré räknas som 0 %. Simulerad kostnad 0,30 %. Minutpriser garanterar inte avslut.')
    with st.expander('Visa utfall per bolag'):
        st.dataframe([{'Bolag':r['company'],'Datum':r['sent'][:10],'Zon':zone_line(r['zone']),
                       'Entré':price(r.get('price')),'Netto':pct(r.get('net')),'Direkt':pct(r['direct']),
                       'Största nedgång':pct(r.get('worst'))} for r in rows],hide_index=True)
