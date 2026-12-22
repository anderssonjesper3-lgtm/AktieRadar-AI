"""Private quote overrides and historical estimates. No sending or shared writes."""
from datetime import time
from day_v65 import MIN,forecast,formatted,regular,replay,inputs
from reaction_v57 import stamp,num,anchor
from news_presentation import pct,price
from zone_v63 import ref_before,symbol,excluded

def calculate(row,now,history,fetch):
    from manual_v62 import reference,pause
    from signal_data_v51 import observed
    now=stamp(now)
    v=row['sends'][0][1].get('view') or {}
    item=row['item']
    reason=pause(item,v) or excluded(item)
    if reason:return dict(reason=reason)
    if excluded(dict(item,risk_v49=v.get('risk_v49') or item.get('risk_v49'),
                     forecast_v59=v.get('forecast_v59') or item.get('forecast_v59'),
                     reaction_v57=v.get('reaction_v57') or item.get('reaction_v57'))):
        return dict(reason='Spärr vid notis')
    pub=stamp(item.get('published'))
    if not pub or pub>now or anchor(pub).date()!=now.date() or not regular(now) or not time(9)<=now.time()<time(17,30):
        return dict(reason='Utanför aktuell handelsdag')
    start=anchor(pub)
    z=v.get('zone63') or {}
    ticker=z.get('ticker') or symbol(item)
    try:bars=fetch(ticker) if ticker else []
    except Exception:bars=[]
    bars=sorted((dict(b,t=stamp(b['t'])) for b in bars if stamp(b.get('t')) and
                 num(b.get('close')) and b['close']>0 and b.get('volume',0)>0 and stamp(b['t'])+MIN<=now),key=lambda b:b['t'])
    path=[(b['t']+MIN,b['close']) for b in bars if b['t']>=start]
    obs=observed(row.get('entry') or {},now) or {}
    checked=stamp(obs.get('checked_at')); t=stamp(obs.get('bar_end'))
    if t and checked and start<t<=checked<=now and num(obs.get('close')) and obs['close']>0 and (not path or t>path[-1][0]):
        path.append((t,obs['close']))
    ref=(ref_before(pub,bars,1,max_age=10).get('ref') or reference(row,now) or
         (row.get('verified_before') or {}).get('ref') or z.get('ref') or (z.get('quote_before') or {}).get('ref'))
    manual=bool(history and 0<=(now-history[-1][0])/MIN<3)
    at,value=path[-1] if path else (None,None)
    if manual:
        at,q,_=history[-1]
        value=q['ask']
        ref=q.get('manual_ref') or ref
    m=forecast(item,now,at,value,ref,manual)
    m['actual']=[(t,p) for t,p in path if at and t<=at]
    if value and at:m.update(at=at,price=value,manual=manual)
    return m

def svg(m):
    """Separate measured prices from interpolated medians and interquartile ranges."""
    t,p=m['at'],m['price']
    actual=m['actual']
    future=[(t,(p,p,p))]+[(u,tuple(p*(1+x/100) for x in vs)) for u,vs in m['path']]
    left=actual[0][0] if actual else t
    right=future[-1][0]
    values=[v for u,v in actual]+[v for u,vs in future for v in vs]
    lo,hi=min(values),max(values)
    pad=max((hi-lo)*.12,p*.001)
    lo-=pad;hi+=pad
    def x(u):return 16+490*(u-left)/(right-left)
    def y(v):return 175-151*(v-lo)/(hi-lo)
    def coords(seq):return ' '.join(f'{x(u):.1f},{y(v):.1f}' for u,v in seq)
    def line(seq,color,dash='none'):
        return f'<polyline points="{coords(seq)}" fill="none" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>'
    def label(xx,yy,s,align='start'):
        return f'<text x="{xx}" y="{yy}" text-anchor="{align}" fill="#E2EDF7" font-size="17">{s}</text>'
    band=[(u,v[0]) for u,v in future]+[(u,v[2]) for u,v in reversed(future)]
    out='<svg xmlns="http://www.w3.org/2000/svg" width="600" height="215" viewBox="0 0 600 215"><rect width="600" height="215" rx="14" fill="#101F32"/>'
    for k in (0,.5,1):
        v=lo+(hi-lo)*k
        out+=f'<path d="M16 {y(v)} H506" stroke="#30455A"/>'+label(590,y(v)+5,f'{v:.4g}'.replace('.',','),'end')
    out+=f'<polygon points="{coords(band)}" fill="#FDCB62" opacity=".18"/>'
    out+=line(actual,'#5EEAD4')+line([(u,v[1]) for u,v in future],'#FCD469','8 5')
    out+=f'<circle cx="{x(t)}" cy="{y(p)}" r="5" fill="#fff"/>'
    if x(t)>120:out+=label(16,202,left.strftime('%H:%M'))
    out+=label(max(50,min(420,x(t))),202,t.strftime('%H:%M'),'middle')+label(506,202,'17:30','end')
    return out+'</svg>'

def render(row,history,now):
    import streamlit as st
    from entry_view_v61 import quotes
    v=row['sends'][0][1].get('view') or {}
    if not v.get('radar64') or v.get('side')!='BULL':return
    m=calculate(row,now,history,quotes)
    source='Manuell säljkurs' if m.get('manual') else 'Fördröjd'
    title='**6.5 · Dagsprognos · test**'
    if m.get('at'):
        title+='  \n'+source+' '+m['at'].strftime('%H:%M')+' · '+price(round(m['price'],4))
    st.markdown(title)
    if m.get('reason'):
        st.caption('Stängning och återstående topp saknas · '+m['reason'])
        return
    st.markdown('**Stängning** · '+formatted(m,m['close'][1])+'  \n**Återstående topp** · '+formatted(m,m['peak']))
    st.caption(f"{m['n']} jämförelsefall · {m['scope']} · före kostnader")
    with st.expander('Prognoskurva och osäkerhet'):
        st.image(svg(m),use_container_width=True)
        st.caption('Turkos = observerade kurser. Vit punkt = startkurs. Streckad = median. Skuggning = mittersta 50 % av jämförelserna.')
        for u,vs in m['path']:
            st.write(u.strftime('%H:%M')+' · '+formatted(m,vs[1]))
        st.caption('Stängningsspann '+pct(m['close'][0])+' till '+pct(m['close'][2])+' · typisk nedgång till lägsta '+pct(m['down']))
        st.caption('Testmodell. Har hittills inte slagit oförändrad kurs i det första historiska testet. Stängning uppskattas från sista registrerade minutavslut. Linjer mellan mätpunkterna är illustrativa. En kort topp kan vara svår att handla på.')

def audit():
    import streamlit as st
    st.header('6.5 · Historiskt test')
    cases,_=inputs()
    st.write('Prognosfel i procentenheter. Lägre är bättre. Jämförelsen antar oförändrad kurs till stängning.')
    rows=[]
    for minute in (30,60,120):
        r=replay(cases,minute)
        row={'Minuter efter start':minute,'Prognoser / möjliga':str(r['n'])+' / '+str(r['eligible'])}
        if r['n']:row.update(dict(zip(('Stängning','Oförändrat','Topp'),[f"{x:.2f}".replace(".",",") for x in r['errors']])))
        rows.append(row)
    st.table(rows)
    st.caption('Positiva nyheter med minutdata inom ±5 minuter. Tid från publicering eller öppning. Bara äldre avslutade fall används. Samma nyhet kan förekomma vid flera tider. Urvalet avser historiska nyheter, även sådana utan Telegram. Resultaten mäter prognosfel före kostnader, inte handelsresultat.')
