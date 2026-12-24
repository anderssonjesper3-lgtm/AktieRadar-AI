"""Public calendar and two-sided scenarios, separate from the trading engine."""
from datetime import datetime,date,timedelta
from html import escape
import streamlit as st
from monitor_v71 import read,ROOT,FILE,ACTIVE,authority,allowed,instant,SCENARIOS,TZ,stamp
from news_presentation import price,pct

def when(c):
    a,b=[date.fromisoformat(c[k]) for k in ('start','end')]
    return (a.strftime('%d/%m')+'–'+b.strftime('%d/%m %Y') if a!=b else
            a.strftime('%d/%m %Y')+(' kl. '+c['time'] if c['time'] else ' · tid saknas'))

def ordered():
    return sorted(read(ROOT/FILE).get('events',{}).values(),key=lambda c:(c['start'],c['time'] or '23:59',-c['impact'],c['company']))

def summary():
    cards=[c for c in ordered() if c['status']=='Planerad']
    if cards:
        c=cards[0]
        st.caption(f"{len(cards)} planerade händelser · Närmast {c['company']} · {when(c)} · {c['certainty']}")

def detail(c):
    score,up,down=SCENARIOS[c['kind']]
    label=c['certainty'] if c['status']=='Planerad' else c['status']
    if c.get('conflict') or c.get('changed_source'):label='Kontrollera ändrad tid'
    color='#FAC96A' if label!='Angivet datum' else '#63E4CE'
    st.markdown(f"""<div style="background:#122236;border:1px solid #34495e;border-left:4px solid {color};border-radius:14px;padding:18px;color:#edfafc">
    <div style="color:{color};font-weight:600">{escape(label)} · {when(c)}</div>
    <div style="font-size:1.55rem;font-weight:700;margin:5px 0">{escape(c['company'])}</div>
    <div>{escape(c['kind'])} · Bevakningsprioritet {score}/100</div>
    <div style="border-top:1px solid #34495e;margin-top:12px;padding-top:12px;color:#75ebc3">↗ {escape(up)}</div>
    <div style="color:#ffaaaa;margin-top:8px">↘ {escape(down)}</div></div>""",unsafe_allow_html=True)
    st.caption('Tänkbara reaktioner. Prioriteten bygger på händelsetyp och anger varken sannolikhet eller förväntad avkastning.')
    if c.get('ranges'):
        for label,sign in [('Positiva kursdagar','up'),('Negativa kursdagar','down')]:
            change,n=c['ranges'][sign]
            st.write(label+' · median '+pct(change)+' till stängning · '+str(n)+' liknande utfall')
        st.caption('Grupperat efter kursriktning. Historiska förändringar mäter även övrig marknadspåverkan.')
    else:st.caption('För få jämförbara utfall för procentintervall. Visar bara möjliga scenarier.')
    if c.get('follow_title'):
        st.write(c['follow_title'])
        if allowed(c.get('follow','')):st.link_button('Öppna uppföljning',c['follow'])
    if c.get('conflict'):st.warning('Olika klockslag i källorna. Alternativ tid '+c['alternative']+'. Påminnelse pausad.')
    if c.get('changed_source'):st.warning('Originalet har ändrats. Påminnelse pausad.')
    if c.get('prices'):
        prices=c['prices'];t,p=prices[-1]
        st.markdown('**Kurs före händelsen**')
        st.write(price(round(p,4))+' · '+stamp(t).strftime('%d/%m %H:%M')+' · '+pct(100*(p/prices[0][1]-1))+' från första mätning')
        if len(prices)>1:
            import pandas as pd
            st.line_chart(pd.DataFrame({'Kurs':[v for _,v in prices]},index=[stamp(t) for t,_ in prices]),height=175)
    else:st.caption('Inga sparade förkurser. Mätning börjar tidigast fyra kalenderdagar före angivet datum.')
    st.markdown('**Källunderlag**')
    st.write(c['title'])
    st.caption('Publicerad '+stamp(c['published']).strftime('%d/%m %Y %H:%M'))
    st.text(c['evidence'])
    if allowed(c['url']):st.link_button('Öppna originalet ↗',c['url'])
    if c.get('checked'):st.caption(('Original hämtat ' if c['readable'] else 'Kunde inte läsa originalet ')+stamp(c['checked']).strftime('%d/%m %H:%M'))
    if authority(c):
        ag=c.get('agency')
        if ag:
            st.caption(('Myndighetsflöde läst ' if ag['ok'] else 'Kunde inte läsa myndighetsflödet ')+stamp(ag['at']).strftime('%d/%m %H:%M'))
            for title,url in ag['hits']:st.link_button('Möjlig träff · '+title,url)
        st.link_button('Extern bevakningskälla',authority(c))
    else:st.caption('Bolagets nyhetsflöde · ingen separat myndighetskälla kopplad')
    if c['alerts']:
        for k,t in c['alerts'].items():st.caption('Telegram · '+k+' · '+stamp(t).strftime('%d/%m %H:%M'))
    elif c['certainty']!='Angivet datum':st.caption('Endast i appen tills datumet är bekräftat.')

def render():
    now=datetime.now(TZ);today=now.date()
    cards=ordered()
    st.subheader('Framtidsradarn')
    st.caption('Svensk tid · Händelser ur publicerade nyheter. Datum och utfall kan ändras.')
    if not cards:
        st.info('Väntar på kalenderdata från nyhetsbevakningen.');return
    active=[c for c in cards if c['status'] in ACTIVE]
    a,b,d=st.columns(3)
    a.metric('Aktiva',len(active))
    b.metric('Inom 7 dagar',sum(0<=(date.fromisoformat(c['start'])-today).days<=7 and c['start']==c['end'] for c in active))
    d.metric('Med klockslag',sum(bool(c['time']) for c in active))
    tab=st.radio('Visa',['Kalender','Hög prioritet','Preliminära','Historik'],horizontal=True,key='filter71')
    rows=[c for c in cards if c['status'] not in ACTIVE] if tab=='Historik' else active
    if tab=='Hög prioritet':rows=[c for c in rows if c['impact']>=75]
    if tab=='Preliminära':rows=[c for c in rows if c['certainty']!='Angivet datum']
    query=st.text_input('Filtrera på bolag eller händelse',key='search71').casefold().strip()
    rows=[c for c in rows if query in (c['company']+' '+c['kind']).casefold()]
    if not rows:
        st.info('Inga matchande händelser.');return
    j=st.selectbox('Välj händelse',range(len(rows)),format_func=lambda n:rows[n]['company']+' · '+rows[n]['kind']+' · '+when(rows[n]),key='select71'+tab+query)
    detail(rows[j])
    st.markdown('**Kalenderöversikt**')
    st.dataframe([{'Datum':when(c),'Bolag':c['company'],'Händelse':c['kind'],'Prioritet':c['impact'],'Läge':c['certainty'] if c['status']=='Planerad' else c['status']} for c in rows],hide_index=True)
    st.caption('Telegram vid angivet datum inom ett dygn. Vid hög prioritet och känd tid kan en extra påminnelse komma 30 minuter före. Ingen handelssignal.')
