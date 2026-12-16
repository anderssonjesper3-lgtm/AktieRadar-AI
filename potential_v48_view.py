"""Compatibility module name: current panel displays 5.0 only."""
import streamlit as st
from news_presentation import compact_view

def render_potential(item,entry,view=None):
    from potential_v48 import latest_observation
    v=view or compact_view(item,latest_observation(entry))
    history=v['history_v55']
    st.markdown('**Kursprognos 5.5 · historisk median vid periodslut**')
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

