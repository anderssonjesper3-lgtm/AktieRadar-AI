"""Compact scenario panel, same figures as Telegram."""
import streamlit as st
from potential_v48 import latest_observation
from news_presentation import compact_view, pct, price

def render_potential(item,entry):
    obs=latest_observation(entry)
    v=compact_view(item,obs)
    p=v['potential']
    st.caption(v['potential_quality'])
    if p.get('scenarios'):
        c1,c2,c3=st.columns(3)
        for col,k,label in zip((c1,c2,c3),('low','mid','high'),('Låg','Mitt','Hög')):
            col.metric(label,pct(p['scenarios'].get(k)))
            if k in (p.get('targets') or {}):col.caption(price(p['targets'][k]))
            if k in (p.get('remaining') or {}):col.caption('Kvar '+pct(p['remaining'][k]))
    for k,value in v['key_figures']:
        if k not in ('Totalpotential (låg/mitt/hög)','Scenarionivåer','Kvar i riktningen') or (k=='Kvar i riktningen' and not p.get('remaining')):
            st.caption(k+': '+value)
    if not p.get('scenarios'):return
    key=str(item.get('id'))
    with st.expander('Beräkna med aktuell Avanza-kurs'):
        p0=st.number_input('Aktuell kurs (kr)',min_value=0.0,step=0.001,format='%.4f',key='potential_price_'+key)
        ref=st.number_input('Kurs före nyheten (0 = modellens referens)',min_value=0.0,step=0.001,format='%.4f',key='potential_ref_'+key)
        if p0>0:
            manual=compact_view(item,obs,p0,ref)
            for k,value in manual['key_figures']:
                if k in ('Kvar i riktningen','2 % kvar, mittscenario','Kursunderlag','Scenarionivåer'):st.write(k+': '+value)
        st.caption('Manuella värden är inte verifierade. Spread och courtage ej medräknade.')
