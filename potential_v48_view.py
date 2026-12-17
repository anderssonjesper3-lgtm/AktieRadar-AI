"""Compatibility module name: current panel displays 5.0 only."""
import streamlit as st
from news_presentation import compact_view

def render_potential(item,entry,view=None):
    from potential_v48 import latest_observation
    v=view or compact_view(item,latest_observation(entry))
    from forecast_v59 import lines as lines59
    snapshots=sorted((entry.get(k) or {} for k in ('pre_alert_snapshot','alert_snapshot','momentum_update_snapshot')),key=lambda s:s.get('sent_at') or '9999')
    first=next((s for s in snapshots if s.get('sent_at')), {})
    frozen=first.get('view') or {}
    f=(frozen.get('forecast_update_v59') if first.get('mode')=='MOMENTUM UPPFÖLJNING' else frozen.get('forecast_v59')) or item.get('forecast_v59') or {}
    if f:
        for k,value in lines59(f):st.write(f"**{k}:** {value}")
        points=f.get('curve') or []
        if len(points)>1:
            import pandas as pd
            st.line_chart(pd.DataFrame(points).set_index('minute')[['low','mid','high']].rename(columns={'low':'P10','mid':'Median','high':'P90'}))
            st.caption('Kursreaktion % från hypotetisk entré · handelsminuter · historiska percentiler, ej livekurs.')
        update=item.get('forecast_update_v59') or {}
        if update.get('result') and update.get('wait')!=f.get('wait'):
            with st.expander('Senare prognosuppdatering 5.9'):
                for k,value in lines59(update):st.write(f"**{k}:** {value}")
    from reaction_curve_v57 import render_reaction_curve
    try:
        render_reaction_curve(item)
    except Exception:
        st.caption('Reaktionskurvan kunde inte visas.')
    individual=v['individual_v56'];main=individual['main']
    st.markdown('**Kursprognos 5.6 · individuell uppskattning**')
    st.caption(individual['status'])
    if main:
        st.metric('Individuell uppskattning · '+main['label'],main['value'])
        st.caption(main['quality']+' · invägt: '+main['used_text'])
    if individual.get('conflict'):st.caption('Modellens uppskattning går emot nyhetens signalriktning.')
    for h in individual['rows']:
        st.write(f"{h['label']}: **{h['value']}** · intervall {h['interval']} · n={h['n']}")
        st.caption(h['basis']+(' · momentum invägt' if h['phase']=='momentum' else ''))
    if individual.get('momentum_status'):st.caption(individual['momentum_status'])
    if individual.get('retrospective'):st.caption('Individuell uppskattning beräknad i efterhand.')
    history=v['history_v55']
    st.markdown('**Historisk referens 5.5 · median vid periodslut**')
    if history['best']:
        b=history['best'];st.metric('Historisk median · '+b['label'],b['close_text'])
    else:st.caption(history['status'])
    if history.get('retrospective'):st.caption('Historisk referens beräknad i efterhand · inte ursprunglig prognos.')
    for h in history['rows']:
        st.write(f"{h['label']}: **{h['close_text']}** · {h['direction_text']} i signalriktning · n={h['n']}")
        st.caption(f"{h['status']} · {h['method']} · intervall {h['interval']} · {h['basis']}")
        if h['market_median'] is not None:st.caption(f"Indexjusterat {h['market_text']} · max {h['max_text']} · motrörelse {h['adverse_text']}")
    if history['rows']:st.caption('Historisk jämförelse, ej validerad prognos och inte faktisk entrékurs.')
    for h in v['multi_horizon']:
        if h.get('source') in ('5.3','5.0 reserv') and 'potential' in h:
            st.caption(f"{h['label']} · separat modell: {h['potential']} max · slut {h['close']} · {h['status']}")
    st.markdown('**Marknadsnyckeltal**')
    for offset in range(0,len(v['market_rows']),2):
        for col,(label,value) in zip(st.columns(2),v['market_rows'][offset:offset+2]):
            col.caption(label)
            col.write(value)

