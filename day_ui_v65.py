"""Private quote overrides and historical estimates. No sending or shared writes."""
from datetime import time
from day_v65 import MIN,forecast,formatted,regular,replay,inputs
from reaction_v57 import HISTORY
from functools import lru_cache

@lru_cache(maxsize=1)
def _load(revision):
    inputs.cache_clear()
    return inputs()

def history_data():
    try:revision=HISTORY.stat().st_mtime_ns
    except OSError:revision=None
    return _load(revision)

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
    from day_v66 import initial
    data=history_data()
    # Use the news features frozen at publication whenever the alert has them.
    item=dict(item,news_score=v.get('score') if num(v.get('score')) else item.get('news_score'),
              news_type=v.get('kind') or item.get('news_type'))
    if num((v.get('features_v50') or {}).get('amount_revenue')):
        item['decision_metrics']={'annual_revenue_pct':v['features_v50']['amount_revenue']}
    m=forecast(item,now,at,value,ref,manual,allow_broad=True,series66=path)
    m['initial']=v.get('day66') or initial(item,now,data)
    m['replayed']=not bool(v.get('day66'))
    m['start']=start
    m['reference']=ref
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

def summary_html(m):
    from html import escape
    source='Manuell säljkurs' if m.get('manual') else 'Fördröjd kurs'
    top='<section class="day65"><div class="day65-title">Dagsprognos 6.6 · test</div>'
    if m.get('reason'):
        info=m.get('initial')
        if info and info['n']>=3:
            top+='<div class="day65-from">Från före nyheten · '+str(info['n'])+' fall</div>'
            top+='<b>Stängning '+pct(info['close'][1])+' · Dagstopp '+pct(info['peak'])+'</b>'
        return top+'<div class="day65-note">'+escape(m['reason'])+'</div></section>'
    def tile(label,change):
        amount,move=formatted(m,change).split(' · ')
        return ('<div><div class="day65-label">'+label+'</div><strong>'+move+'</strong><b>'+amount+'</b></div>')
    text='Grov uppskattning' if m['broad'] else 'Viktad historik'
    if m['n']==1:text='Enstaka jämförelse'
    top+='<div class="day65-from">'+source+' '+m['at'].strftime('%H:%M')+' · '+price(round(m['price'],4))+'</div>'
    top+='<div class="day65-grid">'+tile('Stängning',m['close'][1])+tile('Möjlig topp',m['peak'])+'</div>'
    if m.get('dip',{}).get('n',0)>=3:
        dip=m['dip']
        top+='<div class="day65-from">Rekyl ≥2 % i '+str(dip['n'])+' av '+str(dip['sample'])+' förlopp · '+str(dip['recovered'])+' återtog toppen</div>'
    return top+'<div class="day65-note">'+text+' · '+str(m['n'])+' fall</div></section>'

def profile(st,m):
    info=m.get('initial')
    if not info:return
    with st.expander('Första topp, rekyl och återhämtning'):
        st.markdown('**Från före nyheten** · '+str(info['n'])+' fall')
        if m['replayed']:st.caption('Beräknad i efterhand med tidigare avslutade handelsdagar.')
        st.write('Dagstopp '+pct(info['peak'])+' · Stängning '+pct(info['close'][1]))
        st.caption('Samma bolag '+str(info['own'])+' · jämförbar orderstorlek '+str(info['size_n']))
        for label,model,base in [('Historik från nyhet eller öppning',info,m['reference']),
                                 ('Historik från kursens tidpunkt',m,m.get('price'))]:
            d=model.get('dip') or {}
            if not d.get('sample'):continue
            st.markdown('**'+label+'**')
            st.write(f"Rekyl ≥2 % i {d['n']} av {d['sample']} förlopp")
            if d['n']<3:
                st.caption('För få rekyler för typiska tider och nivåer.')
                continue
            def level(key):
                minutes=round(d[key+'_min'])
                value=pct(d[key])
                if num(base) and base>0:
                    level_price=base*(1+d[key]/100)
                    value+=' · ca '+price(round(level_price,2 if level_price>=1 else 4))
                return f'efter ca {minutes} min · '+value
            st.caption('Medianer för fallen med rekyl · historisk jämförelse')
            st.write('Tidig topp '+level('high'))
            st.write('Lägsta mätpunkt '+level('low'))
            st.write('Typisk rekyl '+pct(d['draw'])+f" · {d['recovered']} av {d['n']} återtog toppen")
            if d['dense']<d['sample']:
                st.caption(f"{d['sample']-d['dense']} av {d['sample']} förlopp har glesa mätpunkter. Rörelser däremellan kan ha missats.")
        st.caption('Topp under minut 1–30, därefter lägsta observerade kurs under minut 31–120. Återhämtning kräver en senare observation minst på den tidiga toppen. Tider och nivåer är separata medianer.')
        if not (m.get('dip') or {}).get('sample'):
            st.caption('Ingen separat rekylstudie från aktuell kurs. Historiken ovan gäller från nyheten.')

def render(row,history,now):
    import streamlit as st
    from entry_view_v61 import quotes
    v=row['sends'][0][1].get('view') or {}
    if not v.get('radar64') or v.get('side')!='BULL':return
    m=calculate(row,now,history,quotes)
    if row.get('inline65'):
        row['day65']=m
    else:
        st.markdown(summary_html(m),unsafe_allow_html=True)
    profile(st,m)
    item=row['item']
    identity=item.get('event_key') or item.get('id') or item.get('title')
    key='curve66_'+repr((item.get('company'),identity,row['first_sent'].isoformat()))
    reason=m.get('reason')
    if not reason and m['n']<3:
        reason='Färre än tre jämförbara fall'
    with st.expander('Prognoskurva och osäkerhet'):
        if reason:
            st.caption('Ingen ny kurva · '+reason)
            previous=st.session_state.get(key)
            if not previous or reason not in (
                'Ange aktuell kurs','Mindre än 15 min kvar','Utanför aktuell handelsdag',
                'För få jämförbara fall','Färre än tre jämförbara fall',
                'Referens före nyheten saknas','Inväntar kurs efter nyheten'):
                return
            # Keep the live summary and risk checks independent of this snapshot.
            m=previous
            source='manuell säljkurs' if m.get('manual') else 'fördröjd kurs'
            st.warning('Historisk prognos · '+source+' från '+m['at'].strftime('%d/%m kl. %H:%M')+
                       '. Kurvan uppdateras inte.')
        else:
            st.session_state[key]=m
        st.caption(f"{m['near']} av {m['n']} liknar bolaget, segmentet eller nyhetstypen. Kursförlopp jämförda i {m['shape_n']} fall.")
        if m['broad']:
            st.caption('Bred historik med andra kursreaktioner och nyhetstyper. Stor osäkerhet.')
        st.caption(m['scope']+' · före kostnader')
        st.image(svg(m),use_container_width=True)
        st.caption('Turkos = observerade kurser. Vit punkt = startkurs. Streckad = median. Skuggning = mittersta 50 % av jämförelserna.')
        for u,vs in m['path']:
            st.write(u.strftime('%H:%M')+' · '+formatted(m,vs[1]))
        st.caption('Mittersta 50 % vid stängning '+pct(m['close'][0])+' till '+pct(m['close'][2])+' · typisk nedgång till lägsta '+pct(m['down']))
        st.caption('Testmodell. Jämför prognosfelen med oförändrad kurs i Prognostest 6.6. Stängning uppskattas från sista registrerade minutavslut. Linjer mellan mätpunkterna är illustrativa. En kort topp kan vara svår att handla på.')

def audit():
    import streamlit as st
    from day_v66 import compare
    st.header('6.6 · Historiskt test')
    cases,_=history_data()
    st.write('Genomsnittligt absolut fel i procentenheter. Lägre är bättre. Samma nyheter jämförs på varje rad.')
    rows=[]
    for minute in (0,30,60,120):
        r=compare(cases,minute)
        rows.append((str(minute)+' min' if minute else 'Nyhet',r))
    def table(labels,indices):
        data=[]
        for name,r in rows:
            row={'Start':name,'Par':r['n']}
            if r['n']:
                row.update({label:f"{r['errors'][i]:.2f}".replace('.',',') for label,i in zip(labels,indices)})
            data.append(row)
        st.table(data)
    st.subheader('Stängning')
    table(('6.5','6.6','Oförändrat'),(0,1,2))
    st.subheader('Högsta kurs')
    table(('6.5','6.6'),(3,4))
    st.caption('6.6 gav prognos i '+', '.join(f"{r['coverage']}/{r['eligible']} ({name})" for name,r in rows)+'.')
    st.caption('Nyhet = tidigare historisk modell vid publicering. Övriga rader jämför med 6.5.2 från observerad kurs inom ±5 minuter. Bara tidigare avslutade fall används. Samma nyhet kan förekomma vid flera tider. Urvalet inkluderar positiva nyheter utan Telegram. Testet visar prognosfel, inte handelsresultat.')
