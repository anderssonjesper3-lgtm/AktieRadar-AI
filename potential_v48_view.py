"""Display the same forecast as Telegram, with optional manual price."""
import streamlit as st
from potential_v48 import lines,latest_observation

def render_potential(item,entry):
    st.markdown('**Dynamisk kurspotential · 4.8**')
    obs=latest_observation(entry)
    for line in lines(item,obs):st.write(line)
    if not (item.get('potential_v48') or {}).get('scenarios'):return
    key=str(item.get('id'))
    if st.checkbox('Beräkna med aktuell Avanza-kurs',key='potential_manual_'+key):
        p=st.number_input('Aktuell kurs (kr)',min_value=0.0,step=0.001,format='%.4f',key='potential_price_'+key)
        ref=st.number_input('Kurs före nyheten (0 = modellens referens)',min_value=0.0,step=0.001,format='%.4f',key='potential_ref_'+key)
        if p>0:
            for line in lines(item,obs,p,ref):st.write(line)
    st.caption('Historiska staplar kan vara fördröjda; manuella kurser är inte verifierade. Inga automatiska order.')
