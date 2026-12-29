import pandas as pd
import streamlit as st
from news_scanner import load_config
from news_ai_pilot import deduplicate_news
from news_presentation import decision_view, local_time
from news_monitor import interval_minutes
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

st.set_page_config(page_title='AktieRadar AI', page_icon='📈', layout='wide')
# Streamlit can retain already imported modules after updating the entry script.
@st.cache_resource(show_spinner=False)
def load_signal_ui(release):
    from importlib import import_module, reload
    import sys
    for name in ('day_v65','day_v66','day_ui_v65','manual_v62','zone_ui_v63','signal_panel_v51','ui_v69','shadow_ui_v68','ui_v70'):
        if name in sys.modules:
            reload(sys.modules[name])
        else:
            import_module(name)
    return True

load_signal_ui('7.1-calendar')
from signal_panel_v51 import render_panel, STYLE
st.markdown(STYLE,unsafe_allow_html=True)
st.markdown("""<div class="radar-brand"><svg width="48" height="48" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="12" fill="#173A43"/><path d="M6 25 H14 L20 11 L27 36 L34 21 H42" stroke="#26D9C7" stroke-width="2.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg><div><div class="radar-brand-name">AKTIERADAR AI</div><div class="radar-sub">AktieRadar 7.1 · Framtidsradarn</div></div></div>""",unsafe_allow_html=True)

# The production monitor is the single source of analysis. Streamlit never
# runs a competing assessment when displaying confirmed notifications.
import json
from pathlib import Path
from urllib.request import Request, urlopen
from news_followup import load_state, stamp

@st.cache_data(ttl=30, show_spinner=False)
def production_snapshot():
    base = 'https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/'
    # A new URL on each cache miss avoids a stale upstream raw-file response.
    revision = str(int(datetime.now(timezone.utc).timestamp()*1000000))
    def read(name):
        req = Request(base+name+'?snapshot='+revision,headers={'User-Agent':'AktieRadar-Streamlit','Cache-Control':'no-cache'})
        with urlopen(req,timeout=10) as response:
            data=response.read(25_000_001)
        if len(data)>25_000_000:
            raise ValueError('Snapshot too large')
        return json.loads(data)
    state=read('news_followup_state.json')
    try:events=read('news_latency.json')
    except (OSError,ValueError):events=[]
    if not isinstance(state,dict) or not isinstance(events,list):
        raise ValueError('Invalid snapshot schema')
    return state,events

def open_archive():
    st.session_state['radar_mode']='Historikkort'

def open_live():
    st.session_state['radar_mode']='Telegram-signaler'

mode=st.sidebar.selectbox('Vy', ['Telegram-signaler','PortföljRadar AI','Framtidsradarn 7.1','Dagsprognos 7.0','Intradag 6.9','Bevakning 6.8','Historikkort','Historik 6.8','Prognostest 6.6','Utvärdering 6.4','Simulerade affärer','Filtertest 6.2','Alla nyheter','📈 Trendradar','🛡 Smart Exit','📊 Motorutvärdering'],key='radar_mode')
def open68(view):
    st.session_state['radar_mode']=view

if mode=='PortföljRadar AI':
    st.button('← Telegram-signaler',on_click=open_live)
    from portfolio_ui import render as render_portfolio
    render_portfolio()
    st.stop()
if mode=='Framtidsradarn 7.1':
    st.button('← Telegram-signaler',on_click=open_live)
    from ui_v71 import render
    st.fragment(run_every=60)(render)()
    st.stop()
if mode=='Dagsprognos 7.0':
    st.button('← Telegram-signaler',on_click=open_live)
    from ui_v70 import render
    st.fragment(run_every=60)(render)()
    st.stop()
if mode=='Intradag 6.9':
    st.button('← Telegram-signaler',on_click=open_live)
    from ui_v69 import render
    st.fragment(run_every=60)(render)()
    st.stop()
if mode in ('Bevakning 6.8','Historik 6.8'):
    st.button('← Telegram-signaler',on_click=open_live)
    if mode=='Bevakning 6.8':
        st.button('Historik och jämförelse',on_click=open68,args=('Historik 6.8',))
    else:
        st.button('Bevakning 6.8',on_click=open68,args=('Bevakning 6.8',))
    from shadow_ui_v68 import render as shadow_view
    shadow_view(mode=='Historik 6.8')
    st.stop()
if mode=='Historikkort':
    st.button('Dagsprognos 7.0 · alla versioner',on_click=open68,args=('Dagsprognos 7.0',))
    st.button('Intradag · sparade lägen och utfall',on_click=open68,args=('Intradag 6.9',))
    st.button('Missade uppgångar och jämförelse',on_click=open68,args=('Historik 6.8',))
    st.button('← Telegram-signaler',on_click=open_live)
    from archive_ui_v67 import render as render_archive
    render_archive()
    st.stop()
if mode=='Telegram-signaler':
    st.button('💼 PortföljRadar AI',type='primary',on_click=open68,args=('PortföljRadar AI',))
    st.button('📈 Dagsprognos 7.0 · mönster och utfall',type='primary',on_click=open68,args=('Dagsprognos 7.0',))
    st.button('Intradag 6.9 · köp- och säljlägen',on_click=open68,args=('Intradag 6.9',))
    st.button('📅 Framtidsradarn 7.1 · kommande besked',on_click=open68,args=('Framtidsradarn 7.1',))
    from ui_v71 import summary as future_summary
    future_summary()
    left68,right68=st.columns(2)
    left68.button('🔎 Bevakning 6.8',on_click=open68,args=('Bevakning 6.8',))
    right68.button('📚 Historikkort',on_click=open_archive)
if mode=='Prognostest 6.6':
    from day_ui_v65 import audit
    audit()
    st.stop()
if mode=='Utvärdering 6.4':
    from audit_v64 import render
    render(production_snapshot)
    st.stop()
if mode=='Filtertest 6.2':
    from review_view_v62 import render
    render()
    st.stop()
if mode=='Simulerade affärer':
    from zone_ui_v63 import results
    results()
    from entry_view_v61 import render_paper
    render_paper()
    st.stop()

def dashboard_data():
    try:
        with st.spinner('Hämtar radarns sparade analys'):
            stored,events=production_snapshot()
        st.session_state['last_production_snapshot']=(stored,events)
        snapshot_source='GitHub · produktionsradarn'
    except Exception:
        if 'last_production_snapshot' in st.session_state:
            stored,events=st.session_state['last_production_snapshot']
            snapshot_source='Senast hämtade produktionsdata'
        else:
            try:
                stored=load_state()
                events=json.loads(Path(__file__).with_name('news_latency.json').read_text())
            except (ValueError,OSError):
                stored,events={},[]
            snapshot_source='Lokal reservkopia'
        st.warning('Kunde inte uppdatera från GitHub. Visar reservdata; nyheter kan saknas.')
    return stored,events,snapshot_source

if mode=='Telegram-signaler':
    @st.fragment(run_every=60)
    def refresh_signals():
        if st.button('Uppdatera nyhetsradar'):
            production_snapshot.clear()
            from entry_view_v61 import quotes
            quotes.clear()
        from ui_v69 import summary
        summary()
        render_panel(*dashboard_data())
    refresh_signals()
    st.stop()
stored,events,snapshot_source=dashboard_data()
if mode=='📊 Motorutvärdering':
    from evaluation_view import render_evaluation
    render_evaluation()
    st.stop()
if mode=='📈 Trendradar':
    from trend_view import render_trend
    render_trend(load_config(),stored)
    st.stop()
if mode=='🛡 Smart Exit':
    from smart_exit_view import render_exit
    render_exit()
    st.stop()
now=datetime.now(timezone.utc)
finished=[e for e in events if e.get('event')=='scan_finished']
latest=finished[-1] if finished else {}
try:
    starts=sorted({stamp(e['scan_started']) for e in events if e.get('event')=='scan_started'})
    recent=[t for t in starts if timedelta(0)<=now-t<timedelta(hours=1)]
    if latest:
        completed=stamp(latest['scan_started'])+timedelta(seconds=float(latest['seconds']))
        age=max(0,(now-completed).total_seconds()/60)
        if age<=7 and snapshot_source.startswith('GitHub'):
            st.success(f'🟢 Nyhetsradar: senaste sparade körning för {age:.1f} min sedan')
        else:
            st.warning(f'Senaste sparade körning för {age:.1f} min sedan – kontrollera aktualiteten.')
        st.caption(f"{snapshot_source} · {len(recent)} starter senaste timmen · {latest['seconds']:.1f} sek bearbetning")
    else:
        st.warning('Driftstatus saknas.')
except (ValueError,TypeError,KeyError):
    st.warning('Driftstatus kunde inte tolkas.')
config=load_config()
result=dict(items=[],eligible_count=latest.get('eligible_count',sum(c.get('segment_verified') is True for c in config['companies'])),
            failures=latest.get('failures',0),diagnostics=latest.get('diagnostics',[]),duplicates=latest.get('duplicates',0))
merged={v['item']['id']:dict(v['item'],published=stamp(v['item']['published']),_stored=True)
        for v in stored.values() if not v.get('superseded_by')}
# Only group cross-source reports when the buyer and a distinctive subject match.
import re
def words(s):
    return set(re.findall(r'[^\W_]{4,}', s.casefold())) - {'contract','contracts','framework','agreement','agreements','ramavtal','upphandling','tilldelningsbeslut','services','service','order','awarded'}
def same_deal(ted, press):
    if ted['company'] != press['company'] or press.get('source') == 'TED':
        return False
    if abs((stamp(ted['published'])-stamp(press['published'])).total_seconds()) > 7*86400:
        return False
    buyer = ted.get('procurement_buyer','').strip()
    body = press['title']+' '+press.get('article_text','')
    if not buyer or ';' in buyer or not re.search(r'(?<!\w)'+re.escape(buyer)+r'(?!\w)',body,re.I):
        return False
    subject = ted['title'].split(' – ',1)[-1]
    shared = words(subject) & words(press['title'])
    shared -= words(buyer) | words(ted['company'])
    return len(shared) >= 2 or bool(ted.get('procurement_number') and ted['procurement_number'] in body)
all_items = deduplicate_news(list(merged.values()))
hidden = set()
for ted in [i for i in all_items if i.get('source')=='TED']:
    candidates = [p for p in all_items if same_deal(ted,p)]
    if len(candidates)==1:
        press = candidates[0]
        press.setdefault('related_procurements',[]).append(ted)
        hidden.add(ted['id'])
active = [i for i in all_items if i['id'] not in hidden and (timedelta(0) <= now-stamp(stored.get(i['id'],{}).get('first_seen',i['published']) if i.get('publication_precision') != 'exact' else i['published']) < timedelta(hours=24) or any(timedelta(0)<=now-stamp(t['published'])<timedelta(hours=24) for t in i.get('related_procurements',[])))]
# Only analysed news confirmed by Telegram belongs on the main news screen.
# Non-alerted events remain in the stored archive for self-evaluation.
from segment_v58 import visible_alert
active=[i for i in active if visible_alert(stored.get(i['id'],{}))]
result = dict(result,items=active)
from news_card_view import render_news_card
st.subheader('Senaste nyheter')
st.caption(f"{result['eligible_count']} bevakade bolag · 5 min planerad skanning")
def received_time(item):
    try:return stamp(stored.get(item['id'],{})['first_seen'])
    except (ValueError,TypeError,KeyError):return stamp(item['published'])
if not active:st.info('Inga analyserade Telegramnotiser senaste 24 timmarna.')
for item in sorted(active,key=received_time,reverse=True):
    render_news_card(item,stored.get(item['id'],{}))
with st.expander('Källkontroll'):
    st.dataframe(pd.DataFrame(result['diagnostics']))
    st.caption(f"Dubbletter: {result['duplicates']} · Källfel: {result['failures']}")
