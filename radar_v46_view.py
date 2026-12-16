"""Unified overview of the stored production news, trend and shadow exit."""
from datetime import datetime, timezone
from pathlib import Path
import json
import streamlit as st
from trend_view import history_snapshot, ranked
from smart_exit_view import snapshot as exit_snapshot
from radar_v46 import build_rows, matches_filter, symbol
from news_presentation import decision_view, local_time

def clear_overview():
    history_snapshot.clear()
    ranked.clear()
    exit_snapshot.clear()

def render_overview(config, stored, active):
    st.header('AktieRadar 4.9 · Samlad radar')
    st.caption('Intradag · Kurspotential · Trend 2–20 börsdagar · Smart Exit. Separata poäng, inte sannolikheter.')
    now=datetime.now(timezone.utc)
    trends=[]
    exits={}
    try:
        cache=history_snapshot()
        asof=now.replace(minute=now.minute//15*15,second=0,microsecond=0)
        trends=ranked(config,cache,stored,asof)
        st.caption('Trendhistorik: '+str(cache.get('generated_at','saknas')))
    except Exception:
        st.warning('Trenddata kunde inte hämtas. Visar övriga analyser utan trendpoäng.')
    try:
        exits=exit_snapshot()
        st.caption('Exitkörning: '+str(exits.get('generated_at','saknas')))
    except Exception:
        st.warning('Exitdata kunde inte hämtas. Ingen aktuell exitbedömning antas.')
    options={symbol(c):c['name'] for c in config.get('companies',[]) if symbol(c)}
    held=st.multiselect('Mina markerade aktier (endast denna session)',sorted(options,key=lambda s:options[s]),format_func=lambda s:options[s]+' · '+s,key='v46_held')
    st.caption('Markering prioriterar korten här, inte handel eller nya bakgrundsjobb. Inga innehav sparas i det publika GitHub-repot.')
    rows=build_rows(config,active,trends,exits,set(held),now)
    a,b,c=st.columns(3)
    a.metric('Nyhetsbolag',sum(bool(r['news']) for r in rows))
    b.metric('Trend ≥70',sum((r['trend'] or {}).get('score',0)>=70 for r in rows))
    c.metric('Exitbevakning',sum(bool(r['exit']) for r in rows))
    mode=st.radio('Visa',['Alla','Intradag','Trend','Exit','Markerade'],horizontal=True,index=1,key='v46_filter')
    query=st.text_input('Sök bolag eller ticker',key='v46_search').strip().casefold()
    visible=[r for r in rows if (query in (r['company']+' '+r['ticker']).casefold() if query else matches_filter(r,mode)) and (not query or mode=='Alla' or matches_filter(r,mode))]
    st.caption(f'{len(visible)} bolag · markerade aktier och aktuella exitvarningar prioriteras.')
    if not visible: st.info('Inga bolag i detta filter.')
    if mode=='Intradag':
        from radar_v46 import timestamp
        visible.sort(key=lambda r: (not r['held'], -(timestamp((r['latest_news'] or {}).get('published')) or datetime.min.replace(tzinfo=timezone.utc)).timestamp()))
    from news_card_view import render_news_card
    for r in visible:
        n,t,e=r['latest_news'],r['trend'],r['exit']
        if n:
            for i in r['news']:
                render_news_card(i,stored.get(i.get('id'),{}),t,r['exit_status'])
        else:
            with st.container(border=True):
                st.subheader(('📌 ' if r['held'] else '')+r['company'])
                a,b=st.columns(2)
                a.metric('Trend',str(t['score'])+'/100' if t else '–')
                b.caption('Smart Exit')
                b.write(r['exit_status'])
                if t:
                    m=t['metrics']
                    st.caption(t['stage']+f' · 5d {m["ret5"]:+.1f} % · 20d {m["ret20"]:+.1f} %')
        if t or e:
            with st.expander('Trend / Exit · '+r['company']):
                if t:
                    m=t['metrics']
                    st.write(t['stage']+f' · 5d {m["ret5"]:+.1f} % · 20d {m["ret20"]:+.1f} %')
                    st.caption('Dagsstapel: '+str(m.get('date','–')))
                    for reason in t.get('risks',[]):st.caption(reason)
                if e:
                    a=e.get('assessment') or {}
                    if r['exit_fresh']:
                        st.write('Över natten: '+str(a.get('overnight','Ej bedömt')))
                        if a.get('reference_stop') is not None:st.write(f'Referensnivå: {a["reference_stop"]:.3f} kr')
                    else:st.caption('Exitdata saknas eller är fördröjd.')
                    for reason in a.get('reasons',[]):st.caption(reason)
    st.caption('Trend och exit är testmodeller. Kontrollera livekurs i Avanza; inga automatiska order.')
