"""Accessible compact news card for both app views."""
import streamlit as st
from news_presentation import compact_view,local_time,number,sv_number
from potential_v48 import latest_observation
from potential_v48_view import render_potential

def render_news_card(item,entry,trend=None,exit_label=None):
    v=compact_view(item,latest_observation(entry))
    from radar_v64 import sent_decision
    snapshot=entry.get('pre_alert_snapshot') or entry.get('alert_snapshot') or {}
    radar=sent_decision(snapshot.get('view'))
    if radar:v.update(score=radar['score'],signal=radar['route'])
    score=v['score']
    side=v['side']
    icon='🟢' if side=='BULL' and number(score) and score>=70 and v['signal'] in ('VAKTA','Stark') else '🔴' if side=='BEAR' and number(score) and score>=70 and v['signal']=='BEAR – VAKTA' else '🟡' if number(score) and score>=50 else '⚪'
    with st.container(border=True):
        st.subheader(icon+' '+v['company'])
        st.caption(local_time(item.get('published'),item.get('publication_precision')=='exact')+' · '+v['kind']+' · '+v['confidence'])
        st.write(v['title'])
        a,b,c=st.columns(3)
        a.metric('Nyhetspoäng',str(score)+'/100' if number(score) else 'Ej bedömd')
        b.metric('Riktning',side)
        c.metric('Risknivå',v['risk_rows'][0][1])
        if len(v['risk_rows'])>1:st.caption(v['risk_rows'][1][1])
        if trend:st.caption('Trend '+str(trend['score'])+'/100 · '+str(trend.get('stage','–'))+' (separat modell)')
        st.caption('Signal: '+v['signal']+' · '+('Telegram bekräftat' if entry.get('directional_alert_sent') or entry.get('pre_alert_sent') else 'Ingen bekräftad Telegramnotis'))
        if radar:
            st.caption('Explosivitet '+str(radar['burst'])+' · Entré '+(str(radar['entry']) if number(radar.get('entry')) else '–'))
        else:
            from first_alert_v60 import lines as first_lines
            snapshot=entry.get('pre_alert_snapshot') or entry.get('alert_snapshot') or {}
            for k,value in first_lines((snapshot.get('view') or {}).get('forecast_v59')):
                st.caption(k+' · '+value)
            render_potential(item,entry,v)
            from segment_v58 import rows as segment_rows
            for k,value in segment_rows(item):st.caption(k+': '+value)
        rows=[(k,value) for k,value in v['financial_rows'] if not k.startswith('Valutakurs')]
        if rows:
            st.markdown('**Ekonomiska nyckeltal**')
            for offset in range(0,len(rows),2):
                for col,(label,value) in zip(st.columns(2),rows[offset:offset+2]):col.metric(label,value)
        if v['impact_short']:st.write('Påverkan: '+v['impact_short'])
        if v['risk_short'] and v['risk_short']!=v['impact_short']:st.caption('Risk: '+v['risk_short'])
        if item.get('review_v47'):st.caption('Granskning: '+str(item['review_v47']))
        if str(v.get('url','')).startswith('https://'):st.link_button('Originalnyhet',v['url'])
        with st.expander('Analysunderlag / tidigare notiser'):
            st.caption('Nyhetsanalys '+str(radar.get('version') or item.get('segment_engine_version') or item.get('engine_version') or item.get('analysis_version') or '–')+' · historiska notiser visas oförändrade')
            if exit_label:st.caption('Smart Exit (separat skuggmodell): '+exit_label)
            financing=(item.get('risk_v49') or {}).get('financing') or {}
            if financing:
                st.write(financing.get('title',''))
                if str(financing.get('url','')).startswith('https://'):st.link_button('Tidigare emissionsbesked',financing['url'])
            if not radar:
                for k,value in (item.get('score_components') or {}).items():st.write(str(k)+': '+str(value))
            for gap in v['missing']:st.write(gap)
            for t in ([item] if item.get('source')=='TED' else [])+item.get('related_procurements',[]):
                st.caption('TED – annonsvärde, ej verifierad leverantörsintäkt')
                for value in t.get('procurement_comparisons',[]):
                    st.write(str(value.get('label'))+': '+str(value.get('amount'))+' '+str(value.get('currency')))
                    for k,label in [('revenue_pct','Andel årsomsättning'),('market_cap_pct','Andel börsvärde')]:
                        if number(value.get(k)):st.write(label+': '+sv_number(value[k])+' %')
                if t is not item and str(t.get('url','')).startswith('https://'):st.link_button('Tilldelningsannons',t['url'])
            for k in ('pre_alert_snapshot','alert_snapshot','momentum_update_snapshot'):
                snap=entry.get(k) or {}
                if snap.get('text'):
                    st.caption(local_time(snap.get('sent_at'))+' · '+str(snap.get('mode','Telegram')))
                    st.text(snap['text'])
        st.caption('Kontrollera livekurs/spread i Avanza. Inga köp- eller säljorder.')
