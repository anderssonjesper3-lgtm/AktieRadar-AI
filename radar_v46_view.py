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
    st.header('AktieRadar 4.8 · Samlad radar')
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
    mode=st.radio('Visa',['Alla','Intradag','Trend','Exit','Markerade'],horizontal=True,key='v46_filter')
    query=st.text_input('Sök bolag eller ticker',key='v46_search').strip().casefold()
    visible=[r for r in rows if (query in (r['company']+' '+r['ticker']).casefold() if query else matches_filter(r,mode)) and (not query or mode=='Alla' or matches_filter(r,mode))]
    st.caption(f'{len(visible)} bolag · markerade aktier och aktuella exitvarningar prioriteras.')
    if not visible: st.info('Inga bolag i detta filter.')
    for r in visible:
        n,t,e=r['latest_news'],r['trend'],r['exit']
        score=n.get('news_score') if n else None
        ns=str(score)+'/100' if score is not None else '–'
        ts=str(t['score'])+'/100' if t else '–'
        label=('📌 ' if r['held'] else '')+r['company']+' · Nyhet '+ns+' · Trend '+ts+' · '+r['status']
        with st.expander(label,expanded=False):
            x,y,z=st.columns(3)
            x.metric('Nyhet',ns)
            y.metric('Trend',ts)
            z.caption('Smart Exit')
            z.write(r['exit_status'])
            st.markdown('**Samlad bedömning**')
            st.write(r['status']+'. '+('Nyhetens riktning: '+str(n.get('direction','Oklar'))+'. ' if n else 'Ingen nyhet i aktuellt nyhetsfilter. ')+('Trend: '+t['stage']+'. ' if t else 'Trendunderlag saknas. ')+('Exit: '+r['exit_status']+'.'))
            if r['held'] and not e: st.info('Markerad, men ingen automatisk skuggepisod finns. Följ faktisk position i Avanza.')
            if n:
                st.markdown('**Nyhet & momentum**')
                for i in r['news']:
                    v=decision_view(i)
                    st.write(local_time(i.get('published'))+' · '+str(i.get('title','')))
                    st.caption(str(i.get('direction','Oklar'))+' · '+str(i.get('news_score','–'))+'/100 · '+str(i.get('analysis_signal','AVVAKTA')))
                    st.write(v.get('impact') or i.get('economic_case',''))
                    if i.get('sector_v46'): st.caption(i['sector_v46']['reason'])
                    if i.get('classifier_v47'): st.caption('Nyhetsklassificering 4.7 · '+i['classifier_v47']['rule'])
                    if i.get('review_v47'): st.warning(i['review_v47'])
                    if v.get('risk'): st.write('Risk: '+v['risk'])
                    entry=stored.get(i.get('id'),{})
                    from potential_v48_view import render_potential
                    render_potential(i,entry)
                    obs=entry.get('observations') or {}
                    good=[(int(k),o) for k,o in obs.items() if str(k).isdigit() and o.get('status')=='OK']
                    if good:
                        slot,o=max(good,key=lambda pair:pair[0])
                        st.write(f'Momentum +{slot} min: {o.get("momentum","–")} · reaktion {o.get("change_pct","–")} %')
                        st.caption('Historisk observation · stapelslut '+str(o.get('bar_end','saknas')))
                    else: st.caption('Ingen bekräftad momentumobservation ännu.')
                    if str(i.get('url','')).startswith('https://'): st.link_button('Originalnyhet',i['url'])
            if t:
                st.markdown('**Trendpotential**')
                m=t['metrics']
                st.write(t['stage']+f' · 5 dagar {m["ret5"]:+.1f} % · 20 dagar {m["ret20"]:+.1f} %')
                st.caption('Senaste kompletta dagsstapel: '+m['date'])
                for reason in t.get('risks',[]): st.write('• '+reason)
            if e:
                st.markdown('**Smart Exit · modellbevakning**')
                a=e.get('assessment') or {}
                st.caption('Senaste BULL-notis: '+str(e.get('latest_signal','saknas')))
                if r['exit_fresh']:
                    st.write('Över natten: '+str(a.get('overnight','Ej bedömt')))
                    if a.get('reference_stop') is not None: st.write(f'Modellens referensnivå: {a["reference_stop"]:.2f} kr')
                    st.caption('Stapelslut: '+str((a.get('quote') or {}).get('bar_end','saknas'))+' · inte din faktiska stop-loss.')
                else: st.warning('Inget aktuellt exitbesked – data saknas eller är fördröjd.')
                for reason in a.get('reasons',[]): st.write('• '+reason)
    st.caption('Trend och exit är testmodeller. Kontrollera livekurs i Avanza; inga automatiska order.')
