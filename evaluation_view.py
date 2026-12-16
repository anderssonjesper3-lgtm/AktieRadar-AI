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
    st.header('Motorutvärdering · 5.0')
    st.caption('Separat, automatisk uppföljning. Dagsutfall är inte avkastning från Telegram. Historiskt rekonstruerade poäng är inte första poäng.')
    from forecast_view_v50 import render_lab
    render_lab()
    from knowledge_bank_v52 import read
    from forecast_v55 import HORIZONS
    bank=read('knowledge_bank_v52.json',{})
    st.markdown('**5.6 · individuell prognos: framåttest och verkliga utfall**')
    for title,key in [('Rekonstruerat framåttest','forecast_replay_v56'),('Frysta liveprognoser – senare utfall','forecast_audit_v56')]:
        data=bank.get(key,{})
        st.caption(title+' · inte godkännande av liveprognoser')
        if any(v.get('n') for v in data.values()):
            st.dataframe(pd.DataFrame([{'Period':label,'Fall':data.get(h,{}).get('n',0),'Medelabsolutfel (pp)':data.get(h,{}).get('mae'),'Referensfel (pp)':data.get(h,{}).get('baseline_mae'),'Riktningsträff (%)':100*data[h]['direction_accuracy'] if data.get(h,{}).get('n') else None} for h,label in HORIZONS]),hide_index=True,use_container_width=True)
        else:st.caption('Inväntar jämförbara avslutade utfall.')
    audit=bank.get('forecast_audit_v55',{})
    st.markdown('**5.5 · frysta prognoser mot senare utfall**')
    st.caption('Följer framtida utfall från samma entréproxy; inte avkastning från faktisk Telegram-affär.')
    if any(v.get('n') for v in audit.values()):
        st.dataframe(pd.DataFrame([{'Period':label,'Avslutade fall':audit.get(h,{}).get('n',0),'Medelabsolutfel (pp)':audit.get(h,{}).get('mae'),'Riktningsträff (%)':100*audit[h]['direction_accuracy'] if audit.get(h,{}).get('n') else None} for h,label in HORIZONS]),hide_index=True,use_container_width=True)
    else:st.caption('Inväntar avslutade 5.5-prognoser.')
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
    notified=[r for r in rows if r.get('alert')]
    forecasts=[r for r in notified if (r['alert'].get('potential_v48') or {}).get('version')=='4.9']
    empirical=[r for r in forecasts if (r['alert'].get('potential_v48') or {}).get('method')=='empirical']
    proxies=[r['outcome']['trade_proxy_v49'] for r in forecasts if (r.get('outcome') or {}).get('trade_proxy_v49')]
    st.markdown('**4.9 · prognoskvalitet**')
    x,y,z=st.columns(3)
    x.metric('Empirisk prognostäckning',f'{len(empirical)}/{len(forecasts)}')
    y.metric('≥2 % efter notis (proxy)',f"{sum(p['hit_2pct'] for p in proxies)}/{len(proxies)}")
    z.metric('Medel motrörelse (proxy)',f"{sum(p['adverse_pct'] for p in proxies)/len(proxies):.1f} %" if proxies else '–')
    st.caption('Endast avslutade, tillräckligt observerade stapelserier. Inte verkliga avslut; kostnader och spread saknas.')
    audits=[r['outcome']['potential_v48'] for r in rows if (r.get('outcome') or {}).get('potential_v48')]
    if audits:
        st.write(f'4.8 empiriska prognoser: {len(audits)} · medel absolut prognosavvikelse {sum(abs(x["mid_error_pct"]) for x in audits)/len(audits):.1f} procentenheter · inom kvartilintervall {sum(x["inside_range"] for x in audits)}/{len(audits)}')
    else: st.caption('4.8: väntar på avslutade empiriska prognoser. Volatilitetsscenarier räknas inte som prognoser.')
    table=[]
    for r in rows:
        first=r['first']; o=r.get('outcome',{}); a=r.get('alert') or {}
        table.append({'Inkom':stamp(r['first_seen']).astimezone(TZ).strftime('%Y-%m-%d %H:%M'),'Bolag':r.get('company'),'Nyhet':r.get('title'),'Motor':first.get('analysis_version'),'Första poäng':first.get('news_score'),'Poängkälla':first.get('source'),'Senaste poäng':r.get('latest',{}).get('news_score'),'Riktning':first.get('direction'),'Telegram':a.get('at'),'Telegram-poäng':a.get('score'),'Slutkurs inkomstdag':o.get('detection_day',{}).get('close'),'D0 kurs':o.get('D0',{}).get('close'),'D0 %':o.get('D0',{}).get('return_pct'),'D1 %':o.get('D1',{}).get('return_pct'),'D3 %':o.get('D3',{}).get('return_pct'),'D5 %':o.get('D5',{}).get('return_pct'),'Efter Telegram proxy %':o.get('post_alert_proxy',{}).get('max_pct'),'Öppningsgap %':o.get('opening_gap_pct'),'Risk 4.9':(a.get('risk_v49') or {}).get('level'),'Efter notis riktad max %':(o.get('trade_proxy_v49') or {}).get('favorable_pct'),'Efter notis riktad min %':(o.get('trade_proxy_v49') or {}).get('adverse_pct'),'Prognos mittscenario %':((a.get('potential_v48') or {}).get('scenarios') or {}).get('mid'),'4.8 metod':(a.get('potential_v48') or {}).get('method'),'4.8 prognosfel (pp)':(o.get('potential_v48') or {}).get('mid_error_pct'),'Granskning':r.get('review'),'Status':r.get('status'),'Källa':r.get('url')})
    df=pd.DataFrame(table).sort_values('Inkom',ascending=False)
    mode=st.selectbox('Visa',['Alla','Möjliga missar och höga poäng utan utfall','Utan första poäng','Telegram'])
    if mode=='Möjliga missar och höga poäng utan utfall': df=df[df['Granskning'].notna()]
    elif mode=='Utan första poäng': df=df[df['Första poäng'].isna()]
    elif mode=='Telegram': df=df[df['Telegram'].notna()]
    st.dataframe(df,use_container_width=True,hide_index=True)
    st.download_button('Exportera vald tabell (CSV)',df.to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='aktieradar-utvardering.csv',mime='text/csv')
    st.caption('D0 är första möjliga handelsdag efter upptäckt. D1/D3/D5 är kumulativa mot stängning före D0. Dagskurser är justerade. Efter Telegram är en stapelbaserad proxy från första hela observerade stapel, inte en exekverad affär.')

