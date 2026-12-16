"""Compatibility module name: current panel displays 5.0 only."""
import streamlit as st
from news_presentation import compact_view

def render_potential(item,entry,view=None):
    from potential_v48 import latest_observation
    v=view or compact_view(item,latest_observation(entry))
    st.markdown('**Prognos 5.0 · 60 minuter**')
    st.caption(v['forecast_status'])
    rows=v['forecast_rows']
    if v['forecast_prediction']:
        for col,(label,value) in zip(st.columns(3),rows[:3]):
            col.metric(label,value)
        for label,value in rows[3:]:st.caption(label+': '+value)
        st.caption('Hypotetisk entréproxy, ej livekurs eller faktisk affär.')
    elif rows:
        for label,value in rows:st.caption(label+': '+value)
    st.markdown('**Marknadsnyckeltal**')
    for offset in range(0,len(v['market_rows']),2):
        for col,(label,value) in zip(st.columns(2),v['market_rows'][offset:offset+2]):
            col.caption(label)
            col.write(value)
