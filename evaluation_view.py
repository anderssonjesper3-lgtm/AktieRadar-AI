"""Streamlit audit, separate from live signals."""
import json
from urllib.request import Request,urlopen
import pandas as pd
import streamlit as st
from datetime import datetime,timezone
from evaluation_journal import load,summarize,stamp,TZ

@st.cache_data(ttl=300,show_spinner=False)
def fetch_journal():
    url='https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/evaluation_journal.json?t='+str(int(datetime.now(timezone.utc).timestamp()))
    try:
        with urlopen(Request(url,headers={'User-Agent':'AktieRadar-Streamlit'}),timeout=10) as response:
            return json.load(response),'GitHub'
    except Exception:
        return load(),'Lokal reservkopia'

def render_evaluation():
    st.header('Motorutvärdering · 4.8')
    st.caption('Separat, automatisk uppföljning. Dagsutfall är inte avkastning från Telegram. Historiskt rekonstruerade poäng är inte första poäng.')
    days=st.selectbox('Period (kalenderdagar)',[14,7,30,90],index=0)
    data,source=fetch_journal()
    result=summarize(data,days)
    rows=result['rows']
    st.caption(f"{source} · Uppdaterad: {data.get('generated_at','saknas')}")
    if not rows:
        st.info('Journalen är tom för vald period. Väntar på nästa historikkörning.')
        return
    a,b,c,d=st.columns(4)
    a.metric('Nyhetsposter',len(rows))
    b.metric('Poängsatta',result['scored'])
    c.metric('Telegram / rätt D0 ≥2 %',f"{result['hits']}/{result['alerts']}")
    d.metric('Möjliga missade bolagsdagar',result['missed'])
    st.caption(f"{result['groups']} jämförbara bolagsdagar. Dubbletter räknas en gång per ticker och handelsdag i statistiken.")
    audits=[r['outcome']['potential_v48'] for r in rows if (r.get('outcome') or {}).get('potential_v48')]
    if audits:
        st.write(f'4.8 empiriska prognoser: {len(audits)} · medel absolut prognosavvikelse {sum(abs(x["mid_error_pct"]) for x in audits)/len(audits):.1f} procentenheter · inom kvartilintervall {sum(x["inside_range"] for x in audits)}/{len(audits)}')
    else: st.caption('4.8: väntar på avslutade empiriska prognoser. Volatilitetsscenarier räknas inte som prognoser.')
    table=[]
    for r in rows:
        first=r['first']; o=r.get('outcome',{}); a=r.get('alert') or {}
        table.append({'Inkom':stamp(r['first_seen']).astimezone(TZ).strftime('%Y-%m-%d %H:%M'),'Bolag':r.get('company'),'Nyhet':r.get('title'),'Motor':first.get('analysis_version'),'Första poäng':first.get('news_score'),'Poängkälla':first.get('source'),'Senaste poäng':r.get('latest',{}).get('news_score'),'Riktning':first.get('direction'),'Telegram':a.get('at'),'Telegram-poäng':a.get('score'),'Slutkurs inkomstdag':o.get('detection_day',{}).get('close'),'D0 kurs':o.get('D0',{}).get('close'),'D0 %':o.get('D0',{}).get('return_pct'),'D1 %':o.get('D1',{}).get('return_pct'),'D3 %':o.get('D3',{}).get('return_pct'),'D5 %':o.get('D5',{}).get('return_pct'),'Efter Telegram proxy %':o.get('post_alert_proxy',{}).get('max_pct'),'Öppningsgap %':o.get('opening_gap_pct'),'4.8 mittscenario %':((a.get('potential_v48') or {}).get('scenarios') or {}).get('mid'),'4.8 metod':(a.get('potential_v48') or {}).get('method'),'4.8 prognosfel (pp)':(o.get('potential_v48') or {}).get('mid_error_pct'),'Granskning':r.get('review'),'Status':r.get('status'),'Källa':r.get('url')})
    df=pd.DataFrame(table).sort_values('Inkom',ascending=False)
    mode=st.selectbox('Visa',['Alla','Möjliga missar och höga poäng utan utfall','Utan första poäng','Telegram'])
    if mode=='Möjliga missar och höga poäng utan utfall': df=df[df['Granskning'].notna()]
    elif mode=='Utan första poäng': df=df[df['Första poäng'].isna()]
    elif mode=='Telegram': df=df[df['Telegram'].notna()]
    st.dataframe(df,use_container_width=True,hide_index=True)
    st.download_button('Exportera vald tabell (CSV)',df.to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='aktieradar-utvardering.csv',mime='text/csv')
    st.caption('D0 är första möjliga handelsdag efter upptäckt. D1/D3/D5 är kumulativa mot stängning före D0. Dagskurser är justerade. Efter Telegram är en stapelbaserad proxy från första hela observerade stapel, inte en exekverad affär.')
