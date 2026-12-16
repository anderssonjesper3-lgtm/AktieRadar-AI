import pandas as pd
import streamlit as st
from news_scanner import load_config
from news_ai_pilot import deduplicate_news
from news_presentation import decision_view, local_time
from news_monitor import interval_minutes
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

st.set_page_config(page_title='AktieRadar AI', page_icon='📈', layout='wide')
st.markdown("""<style>
.stApp, [data-testid="stHeader"] {background:#0B1424;color:#F1F5F9;}
.stApp p,.stApp label,.stApp h1,.stApp h2,.stApp h3 {color:#F1F5F9;}
[data-testid="stCaptionContainer"] p {color:#B9C9DB !important;}
[data-testid="stMetric"] {background:#14263A;border:1px solid #294158;border-radius:12px;padding:10px;}
[data-testid="stMetricValue"] {font-size:clamp(1rem,3vw,1.55rem);}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:#294158 !important;border-radius:16px !important;}
[data-testid="stMetricValue"] {color:#26D9C7 !important;font-weight:700;}
[data-testid="stMetricLabel"] * {color:#CBD5E1 !important;}
[data-testid="stExpander"] details {background:#17263B;border:1px solid #263B50;border-radius:12px;}
[data-testid="stExpander"] summary {padding:14px;color:#F1F5F9;}
[data-testid="stExpander"] summary p {color:#F1F5F9;font-weight:600;}
/* News-card headers only; keep the native accessible expander and its contents. */
[class*="st-key-news-card-green-"] {--news-accent:#4ADE80;}
[class*="st-key-news-card-red-"] {--news-accent:#FB7185;}
[class*="st-key-news-card-yellow-"] {--news-accent:#FACC15;}
[class*="st-key-news-card-orange-"] {--news-accent:#FDBA74;}
[class*="st-key-news-card-gray-"] {--news-accent:#CBD5E1;}
[data-testid="stExpander"] summary p:has(> strong):has(> span:first-child):has(> span:last-child) {
    position:relative;display:block;padding:2px 0 2px 15px;
    margin:0;line-height:1.45;overflow-wrap:anywhere;white-space:normal;
}
[data-testid="stExpander"] summary p:has(> strong):has(> span:first-child):has(> span:last-child) > span:first-child {
    position:absolute;left:0;top:3px;bottom:3px;width:4px;
    background:var(--news-accent,currentColor);border-radius:8px;
    font-size:0;overflow:hidden;
}
[data-testid="stExpander"] summary p:has(> strong):has(> span:first-child):has(> span:last-child) > strong {
    display:block;color:#F1F5F9;font-size:1.05rem;font-weight:700;
}
[data-testid="stExpander"] summary p:has(> strong):has(> span:first-child):has(> span:last-child) > span:last-child {
    display:block;margin-top:3px;color:var(--news-accent) !important;
    font-size:1rem;font-weight:600;
}
[class*="st-key-news-card-"] [data-testid="stExpander"] details:has(> summary p > strong) {
    border:1px solid #263B50;border-radius:14px;background:#17263B;
}
[class*="st-key-news-card-"] [data-testid="stExpander"] summary:has(p > strong) {padding:14px 12px;align-items:center;}
[class*="st-key-news-card-"] [data-testid="stExpander"] summary:has(p > strong):hover {background:#1D3047;border-radius:14px;}

.stButton button,.stLinkButton a {background:#26D9C7;color:#0B1424;border:0;border-radius:10px;}
.stButton button p,.stLinkButton a p {color:#0B1424;font-weight:600;}
[data-testid="stAlert"] {background:#23364b !important;}
[data-testid="stAlert"] * {color:#F1F5F9 !important;}
.brand {display:flex;align-items:center;gap:14px;margin:8px 0 20px;}
.brand-name {font-size:clamp(24px,5vw,38px);font-weight:800;letter-spacing:1px;color:#26D9C7;}
.brand-sub {color:#CBD5E1;font-size:14px;}
.brand-status {color:#26D9C7;font-size:12px;letter-spacing:1.5px;font-weight:600;}
</style>
<div class="brand"><svg width="52" height="52" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="12" fill="#173A43"/><path d="M6 25 H14 L20 11 L27 36 L34 21 H42" stroke="#26D9C7" stroke-width="2.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg><div><div class="brand-name">AKTIERADAR AI</div><div class="brand-sub">Svensk börsbevakning</div></div></div>
<div class="brand-status">● NYHETSRADAR · 5.0</div>
""", unsafe_allow_html=True)
st.caption('Mid Cap · Small Cap · First North')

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

if st.button('Uppdatera nyhetsradar'):
    production_snapshot.clear()
    from radar_v46_view import clear_overview
    clear_overview()
    st.rerun()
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
mode=st.sidebar.selectbox('Radar / fördjupning', ['Samlad radar 5.0','⚡ Snabbradar','📈 Trendradar','🛡 Smart Exit','📊 Motorutvärdering'])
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
strong = [i for i in active if (i.get('news_score') or 0) >= 70 and
          ((i.get('direction') == 'Positiv' and i.get('analysis_signal') == 'VAKTA') or
           (i.get('direction') == 'Negativ' and i.get('analysis_signal') == 'BEAR – VAKTA'))]
# Display filtering is independent of alert eligibility.
from news_presentation import select_visible_news
total=len(active)
priority=[i for i in active if i in strong or any(stored.get(i['id'],{}).get(k) for k in ('pre_alert_sent','directional_alert_sent','momentum_update_sent'))]
review_items=[i for i in active if i.get('news_score') is None]
a,b,c=st.columns(3)
a.metric('Inkomna · 24 h',total)
b.metric('Telegram / starka',len(priority))
c.metric('Oklassificerade',len(review_items))
news_filter=st.radio('Nyhetsfilter',['50+ / granskning','Telegram / starka','Alla nyheter'],horizontal=True)
active=select_visible_news(active,priority,news_filter)
st.caption(f'Visar {len(active)} av {total} nyheter · Telegramgränser oförändrade.')
if not active:
    st.info('Inga nyheter i valt filter. Välj Alla nyheter för hela flödet.' if total else 'Inga sparade nyheter inom 24 timmar. Kontrollera driftstatus ovan.')
result = dict(result,items=active)
if mode=='Samlad radar 5.0':
    from radar_v46_view import render_overview
    render_overview(config,stored,active)
    st.stop()
from news_card_view import render_news_card
st.subheader('Senaste nyheter')
st.caption(f"{result['eligible_count']} bevakade bolag · 5 min planerad skanning")
def received_time(item):
    try:return stamp(stored.get(item['id'],{})['first_seen'])
    except (ValueError,TypeError,KeyError):return stamp(item['published'])
for item in sorted(active,key=received_time,reverse=True):
    render_news_card(item,stored.get(item['id'],{}))
with st.expander('Källkontroll'):
    st.dataframe(pd.DataFrame(result['diagnostics']))
    st.caption(f"Dubbletter: {result['duplicates']} · Källfel: {result['failures']}")
