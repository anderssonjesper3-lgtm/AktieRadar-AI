"""Read the independent forecast lab, display actual out-of-sample results."""
from datetime import datetime,timezone
from urllib.request import Request,urlopen
import json
import streamlit as st
import pandas as pd
from forecast_v50 import load_cache
@st.cache_data(ttl=300,show_spinner=False)
def fetch_lab():
    url='https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/forecast_v50_cache.json'
    try:
        with urlopen(Request(url+'?t='+str(int(datetime.now(timezone.utc).timestamp())),headers={'User-Agent':'AktieRadar-Streamlit'}),timeout=10) as response:
            return json.load(response),'GitHub'
    except Exception:return load_cache(),'Lokal reservkopia'
def render_lab():
    st.subheader('5.0 · Prognoslaboratorium')
    data,source=fetch_lab()
    if not data:
        st.info('Väntar på första historikkörningen. Inga validerade sannolikheter ännu.')
        return
    st.caption(source+' · '+str(data.get('generated_at','–'))+' · rekonstruerade 5-minutersstaplar, inte verkliga avslut')
    c=data.get('coverage') or {}
    st.write(f"Historik: {len(data.get('cases',[]))} fall · {c.get('downloaded',0)}/{c.get('requested',0)} symboler hämtade i senaste batchen")
    if 'rows_with_download' in c:
        st.caption(f"Användbara kursfönster: {c['rows_with_usable_window']}/{c['rows_with_download']} nyheter med hämtad kursdata. Övriga får inte räknas som nollutfall.")
    phases={'Vid upptäckt':'initial','Vid Telegram':'alert','Efter kursuppföljning':'update'}
    phase=phases[st.selectbox('Prognosfas',list(phases))]
    report=(data.get('reports') or {}).get(phase) or {}
    st.caption('Kronologiskt modellval och kalibrering; sista cirka 25 % av handelsdagarna är separat kontroll. Modeller får endast träna på tidigare avslutade utfall.')
    st.write('Vald modell: '+str(report.get('chosen') or 'Ingen')+' · '+('Historisk spärr godkänd' if report.get('ready') else 'Skuggläge – ej validerad'))
    table=[]
    for model,metrics in (report.get('holdout') or {}).items():
        table.append(dict(Modell=model,**metrics))
    if report.get('validated'):table.append(dict(Modell='Vald + kalibrering',**report['validated']))
    if table:st.dataframe(pd.DataFrame(table),hide_index=True,use_container_width=True)
    st.caption('Brier: lägre bättre. MAE: absolut prognosfel i procentenheter. Intervalltäckning: andel inom 10–90 %-intervallet.')
    bins=(report.get('calibration') or {}).get('p_up2') or []
    if bins:
        st.write('Kalibrering på modellvalsperioden (+2 %):')
        st.dataframe(pd.DataFrame(bins),hide_index=True,use_container_width=True)
    cases=[x for x in data.get('cases',[]) if x.get('phase')==phase]
    if cases:
        rows=[dict(Bolag=x['features'].get('company'),Tid=x['at'],Nyhetstyp=x['features'].get('kind'),Poäng=x['features'].get('score'),**{k:v for k,v in x['outcome'].items() if k!='close_returns'}) for x in cases]
        st.download_button('Exportera 5.0 kursutfall (CSV)',pd.DataFrame(rows).to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='aktieradar-v50-kursutfall.csv',mime='text/csv')
        st.download_button('Exportera separat test (JSON)',json.dumps(report.get('holdout_predictions',[]),ensure_ascii=False,indent=2),file_name='aktieradar-v50-holdout.json',mime='application/json')
