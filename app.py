import pandas as pd
import streamlit as st
from news_scanner import load_config
from news_ai_pilot import deduplicate_news
from news_presentation import decision_view, local_time
from news_monitor import interval_minutes
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

st.set_page_config(page_title='MidCap News', page_icon='📈', layout='wide')
st.markdown("""<style>
.stApp, [data-testid="stHeader"] {background:#0B1424;color:#F1F5F9;}
.stApp p,.stApp label,.stApp h1,.stApp h2,.stApp h3 {color:#F1F5F9;}
[data-testid="stCaptionContainer"] p {color:#B9C9DB !important;}
[data-testid="stMetric"] {background:#17263B;border:1px solid #263B50;border-radius:14px;padding:14px;}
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
<div class="brand"><svg width="52" height="52" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="12" fill="#173A43"/><path d="M6 25 H14 L20 11 L27 36 L34 21 H42" stroke="#26D9C7" stroke-width="2.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg><div><div class="brand-name">MIDCAP NEWS</div><div class="brand-sub">Svensk börsbevakning</div></div></div>
<div class="brand-status">● NYHETSRADAR</div>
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
    events=read('news_latency.json')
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
mode=st.sidebar.selectbox('Radar / fördjupning', ['Samlad radar 4.8','⚡ Snabbradar','📈 Trendradar','🛡 Smart Exit','📊 Motorutvärdering'])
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
# News-first notifications are prioritized too; keep other low scores hidden.
prioritized = [i for i in active if i in strong or
               stored.get(i['id'],{}).get('pre_alert_snapshot',{}).get('policy')=='news-first-v43']
hidden_count = len(active) - len(prioritized)
show_all = st.checkbox('Visa även bortfiltrerade nyheter', value=False)
review_items=[i for i in active if i.get('news_score') is None]
show_review=st.checkbox(f'Visa även oklassificerade ({len(review_items)})',value=False)
if not show_all:
    active = prioritized + [i for i in review_items if show_review and i not in prioritized]
    st.caption(f'{hidden_count} övriga nyheter före granskningsfilter.')
result = dict(result,items=active)
if mode=='Samlad radar 4.8':
    from radar_v46_view import render_overview
    render_overview(config,stored,active)
    st.stop()
config = load_config()
covered = sum(bool(c.get('feeds')) for c in config['companies'] if c.get('segment_verified') and c.get('segment') in ('Mid Cap', 'Small Cap', 'First North'))
a,b,c = st.columns(3)
a.metric('Nyheter · 24 h', len(result['items']))
mid_count = sum(c.get('segment') == 'Mid Cap' and c.get('segment_verified') for c in config['companies'])
small_count = sum(c.get('segment') == 'Small Cap' and c.get('segment_verified') for c in config['companies'])
first_count = sum(c.get('segment') == 'First North' and c.get('segment_verified') for c in config['companies'])
st.caption(f'Mid Cap: {mid_count} · Small Cap: {small_count} · First North: {first_count}')
b.metric('BULL · ≥70', sum(i.get('analysis_signal')=='VAKTA' for i in result['items']))
c.metric('BEAR · ≥70', sum(i.get('analysis_signal')=='BEAR – VAKTA' for i in result['items']))
st.caption(f"Bevakningslista: {result['eligible_count']} bolag · Gemensamma källor: {len(config.get('shared_feeds', []))} · BULL/BEAR visar riktade VAKTA-signaler, inte köp- eller säljorder.")
if not config.get('universe_complete'):
    st.caption('Fullständig nyhetstäckning är inte verifierad.')
if result['failures']:
    st.write('⚠️ Källfel: bevakningen är ofullständig.')
if not result['items']:
    st.write('Inga nyheter i valt filter. Stark BULL/BEAR kräver minst 70 poäng. Visa även bortfiltrerade nyheter för hela flödet.')
st.subheader('Marknadspuls')
st.caption('Senaste 24 timmarna · Stark BULL/BEAR från 70 poäng')
st.caption('Poäng visar betydelse, inte sannolikhet för en kursrörelse.')
def received_time(item):
    entry = stored.get(item['id'], {})
    try:
        return stamp(entry['first_seen']), True
    except (KeyError, TypeError, ValueError):
        return stamp(item['published']), False

def feed_time(item):
    candidates = [received_time(item)] + [received_time(t) for t in item.get('related_procurements', [])]
    return max(candidates, key=lambda pair: pair[0])

for item in sorted(result['items'], key=lambda x: (feed_time(x)[0], stamp(x['published'])), reverse=True):
    received, recorded = feed_time(item)
    local_received = received.astimezone(ZoneInfo('Europe/Stockholm'))
    time_label = local_received.strftime('%H:%M') if recorded or item.get('publication_precision') != 'day' else local_received.strftime('%d/%m')
    time_label += '' if recorded else ' (publ.)'
    view = decision_view(item)
    direction = item.get('direction', 'Oklar')
    marker = {'Positiv':'green', 'Negativ':'red', 'Blandad':'yellow', 'Osäker':'orange', 'Oklar':'gray'}.get(direction, 'gray')
    score = item.get('news_score')
    score_label = f'{score}/100' if score is not None else 'Ej poängsatt'
    if score is not None and 50 <= score < 70 and direction in ('Positiv', 'Negativ'):
        marker = 'yellow'
        score_label += ' · Intressant'
    source_label = ' · 🏛 UPPHANDLING' if item.get('source') == 'TED' else ''
    type_label = item.get('news_type') or 'Nyhet'
    signal_label = item.get('analysis_signal', 'AVVAKTA')
    if score is not None and score >= 70 and signal_label == 'AVVAKTA':
        marker = 'yellow'
        score_label += ' · Bedöm risk'
    # Inline markdown keeps the native disclosure control clickable. CSS places
    # the marker and status on separate visual rows, also on small screens.
    def label_text(value):
        return re.sub(r'([\\*_\[\]<>`])', r'\\\1', str(value)).replace('\n',' ')
    heading = label_text(f"{time_label} · {item['company']}")
    status = label_text(f"{view['side']} · {type_label} · {score_label}{source_label}")
    card_label = f":{marker}[▌] **{heading}** :{marker}[{status}]"
    card_key = 'news-card-'+marker+'-'+re.sub(r'[^A-Za-z0-9_-]', '-',str(item['id']))
    # Older Streamlit releases did not expose a key on containers.
    try:
        card = st.container(key=card_key)
    except TypeError:
        card = st.container()
    with card, st.expander(card_label, expanded=False):
        st.subheader(item['company'])
        st.markdown('**'+item['title']+'**')
        from potential_v48_view import render_potential
        render_potential(item,stored.get(item['id'],{}))
        st.write({'Positiv':'🟢','Negativ':'🔴','Blandad':'🟡','Osäker':'🟠'}.get(item['direction'],'⚪') + ' ' + item['direction'])
        publication = stamp(item['published'])
        if item.get('publication_precision') == 'exact':
            publication_label = publication.astimezone(ZoneInfo('Europe/Stockholm')).strftime('%Y-%m-%d %H:%M') + ' svensk tid'
        else:
            publication_label = publication.date().isoformat() + ' (exakt tid ej verifierad)'
        st.caption(f"Publicerad: {publication_label} · {item['direction']} · Betydelse: {item['importance']}")
        is_v4 = item.get('analysis_version') in ('4.0', '4.1', '4.2', '4.3')
        if is_v4:
            st.write('**Bedömning:** ' + item.get('potential_label','AVVAKTA'))
            st.caption('Signal: '+signal_label+' · Tillförlitlighet: '+item.get('confidence','Ej bedömd'))
            cards = view['financial_rows']
            for offset in range(0,len(cards),2):
                cols = st.columns(2)
                for col,(label,value) in zip(cols,cards[offset:offset+2]):
                    col.metric(label,value)
            context=view.get('market_context') or {}
            if context:
                st.markdown('**Historisk kontext 4.3 (aktiv)**' if context.get('version')=='4.3' else '**Historisk kontext 4.3 (testläge)**')
                returns=context.get('returns',{})
                if returns:
                    cols=st.columns(3)
                    for col,n in zip(cols,('1','5','20')):
                        col.metric(n+' börsdagar',f"{returns[n]:+.1f} %" if n in returns else '–')
                    st.caption('Stängningskurs t.o.m. '+context['price_asof'])
                else:st.caption('Historiska kursdata saknas eller är inaktuella.')
                st.caption(f"Arkiverade tidigare nyheter: {context.get('prior_count_30d',0)} senaste 30 dagar, {context.get('prior_count_90d',0)} senaste 90 dagar. Arkivet är inte komplett.")
                for note in context.get('notes',[]):st.write('• '+note)
                for old in context.get('similar_events',[]):st.write(old['published'][:10]+' · '+old['title'])
                if context.get('adjustment') is not None:
                    st.caption(f"Aktiv justering: {context['applied_adjustment']:+g} · Slutpoäng: {context['candidate_score']}" if context.get('version')=='4.3' and context.get('applied_adjustment') is not None else f"Experimentell justering: {context['adjustment']:+d} · Testpoäng: {context['candidate_score']} (styr inte Telegram).")
                research=context.get('research') or {}
                if research:
                    st.write('**Överraskningsvärde (hypotes):** '+research['novelty'])
                    expectation=research.get('expectation',{})
                    if expectation:
                        st.write('Förväntansindikator (test): '+expectation['label'])
                        if 'volume_5d_ratio' in expectation:
                            st.caption(f"Volym 1d {expectation['volume_1d_ratio']:.2f}× · 5d {expectation['volume_5d_ratio']:.2f}× tidigare 20 dagars median. Till och med {expectation['asof']}.")
                            st.caption('Ovanlig handel är inte belägg för informationsläckage.')
                    acc=research.get('acceleration',{})
                    if acc:st.write(f"Mot föregående jämförbara order: {acc['change_pct']:+.1f} % · {acc['previous_title']}")
                    st.write('Intäktshastighet: '+research['cash_timing'])
                    st.write(f"Tidigare positiva kommersiella besked, 3 dagar: {research['related_3d_count']}")
                    for title in research.get('related_3d',[]):st.caption(title)
                    reaction=research['reaction']
                    st.write(f"Reaktionshistorik: {reaction['label']} (n={reaction['n']})")
                    if reaction.get('median_retention_pct') is not None:st.caption(f"Median bibehållen observerad reaktion: {reaction['median_retention_pct']} %")
                    daily=research.get('daily_risk',{})
                    if daily:st.caption(f"ATR14: {daily['atr14_pct']} % · Normal dagsomsättning (estimat): {daily['median_turnover_sek']:,} kr")
                    health=research.get('health',{})
                    if 'operatingMargins' in health:st.caption(f"Rapporterad rörelsemarginal (profil): {100*health['operatingMargins']:.1f} %")
                    for title in health.get('prior_risk_titles',[]):st.caption('Tidigare riskbesked: '+title)
                st.caption('Förväntningar är en hypotes, inte verifierad konsensus.')
            st.markdown('**Vad har hänt?**')
            for fact in view['facts']:
                st.write('• '+fact)
            st.caption(item.get('decision_novelty',''))
            st.markdown('**Varför är det intressant?**')
            st.write(view['impact'])
            st.markdown('**Vad kan tala emot?**')
            st.write(view['risk'])
            if view['excerpts']:
                st.markdown('**Viktigt ur originaltexten**')
                st.write(view['excerpts'][0])
            if view['missing']:
                st.markdown('**Att kontrollera**')
                for gap in view['missing']:
                    st.write('• '+gap)
            with st.expander('Analysunderlag och datakvalitet'):
                st.caption('Motor '+item.get('analysis_version','')+' · '+item.get('decision_basis','')+' · Poäng är inte en kursprognos.')
                for label,value in (item.get('score_components') or {}).items():
                    st.write(f'{label}: {value} poäng')
                for excerpt in item.get('decision_evidence',[]):
                    st.write(excerpt)
                st.caption(item.get('analysis_scope',''))
                if item.get('article_text'):
                    st.write(item['article_text'])
        else:
            st.caption('Tidigare analysversion · '+item.get('analysis_scope',''))
            st.write('**Vad har hänt?** '+item.get('summary_sv','Se originalmeddelande.'))
            st.write('**Ekonomisk påverkan:** '+item.get('economic_case','Ej bedömd'))
            st.write('**Risk:** '+item.get('risk','Kontrollera originalet'))
            with st.expander('Originaltext och analysunderlag'):
                st.write(item.get('article_text') or 'Originaltext kunde inte hämtas.')
        if item.get('related_procurements'):
            st.markdown('**Samlad affärsinformation**')
            st.caption('Automatisk koppling baserad på beställare och innehåll – kontrollera att det är samma kontrakt. Beloppen summeras inte.')
            for related in sorted(item['related_procurements'],key=lambda x:stamp(x['published'])):
                st.write('TED · '+stamp(related['published']).date().isoformat()+' · '+related['title'])
                st.write(related.get('procurement_text',''))
                st.link_button('Tilldelningsannons · '+related.get('procurement_number',related['id']),related['url'])
            st.write('Pressmeddelande · '+item['title'])
        for tender in ([item] if item.get('source') == 'TED' else []) + item.get('related_procurements', []):
            st.markdown('**Upphandlingsvärde · TED**')
            st.caption('Annonsvärde, inte verifierad intäkt för vinnaren. Jämförelse endast i samma valuta.')
            if not tender.get('procurement_comparisons'):
                st.write('Värde saknas eller kunde inte tolkas entydigt.')
            for value in tender.get('procurement_comparisons', []):
                st.write(f"{value['label']}: {value['amount']:,.0f} {value['currency']}")
                if 'revenue_pct' in value:
                    st.write(f"Andel av årsomsättning: {value['revenue_pct']:.2f} %")
                if 'market_cap_pct' in value:
                    st.write(f"Andel av börsvärde: {value['market_cap_pct']:.2f} %")
            if item.get('source') == 'TED':
                st.caption('Inget matchat pressmeddelande')
        profile = item.get('company_profile', {})
        if profile:
            with st.expander('Bolagsdata och finansiellt underlag'):
                for key, label in [('totalRevenue','Rapporterad omsättning'),('marketCap','Börsvärde'),('totalCash','Kassa'),('totalDebt','Skulder')]:
                    value = profile.get(key)
                    if isinstance(value,(int,float)):
                        currency = profile.get('currency' if key=='marketCap' else 'financialCurrency') or 'valuta okänd'
                        st.write(f'{label}: {value/1e6:,.1f} miljoner {currency}')
                if profile.get('source'):
                    st.link_button('Bolagsdata · Yahoo Finance',profile['source'])
                if profile.get('status') != 'ok':
                    st.caption('Vissa bolagsuppgifter kunde inte hämtas. Det påverkar bara de jämförelser som kräver dem.')
                if not is_v4 and item.get('order_comparison'):
                    comparison = item['order_comparison']
                    st.write(f"Belopp relativt omsättning: {comparison['revenue_ratio_pct']} %")
                    st.caption(comparison['note'])
        st.markdown('**Marknadens reaktion**')
        entry = stored.get(item['id'],{})
        preliminary = entry.get('pre_alert_snapshot') or {}
        if preliminary.get('text'):
            with st.expander('🟡 Telegram – förhandsnotis'):
                st.caption('Bekräftat av Telegram: '+local_time(preliminary.get('sent_at')))
                st.text(preliminary['text'])
        sent = entry.get('alert_snapshot') or {}
        if sent.get('text'):
            with st.expander('Telegram – exakt skickat meddelande'):
                st.caption('Bekräftat av Telegram: '+local_time(sent.get('sent_at'))+' · Senare ombedömningar kan skilja sig.')
                st.text(sent['text'])
        elif entry.get('directional_alert_sent'):
            st.caption('Telegram bekräftat '+local_time(entry['directional_alert_sent'])+' · Äldre notis utan sparad meddelandetext.')
        update = entry.get('momentum_update_snapshot') or {}
        if update.get('text'):
            with st.expander('📊 Telegram – momentumuppföljning'):
                st.caption('Bekräftat av Telegram: '+local_time(update.get('sent_at')))
                st.text(update['text'])
        observations = entry.get('observations',{})
        if not observations:
            st.write('Väntar på schemalagd kurskontroll.')
        for slot, obs in sorted(observations.items(),key=lambda pair:int(pair[0])):
            st.write(f"+{slot} min: {obs['status']}")
            if obs['status']=='OK':
                st.write(f"Kursreaktion: {obs['change_pct']:+.2f} % · Relativ volym: {obs['relative_volume']:.2f}×")
                st.write(obs['momentum']+' momentum · '+obs['reaction'])
                st.caption(f"Stapelslut: {obs['bar_end']} · Dataålder vid kontroll: {obs['age_minutes']} min")
        st.link_button('Originalkälla', item['url'])
        alternatives = [v for v in item.get('variants', []) if v.get('url') and v['url'] != item['url']]
        if alternatives:
            st.caption(f"Samma nyhet · {len(alternatives)+1} källversioner · En gemensam bedömning")
            for variant in alternatives:
                st.markdown('[' + variant.get('title','Alternativ version').replace('[','').replace(']','') + '](' + variant['url'] + ')')
        st.caption('Regelbaserad bedömning med originalutdrag när tillgängliga, inte kursprognos.')
with st.expander('Källkontroll'):
    st.write(f"Dubbletter: {result['duplicates']}")
    st.dataframe(pd.DataFrame(result['diagnostics']))
    for source in result['diagnostics']:
        st.markdown('**' + source['feed'] + '**')
        st.write(f"Inlästa: {source['raw_items']} · Matchade: {source['matched']}")
        samples = source.get('sample_headlines', [])
        if samples:
            st.dataframe(pd.DataFrame(samples))
st.subheader('Bevakningsschema · svensk tid')
st.table(pd.DataFrame([('Hela dygnet', '5 min')], columns=['Tid', 'Planerat intervall']))
st.caption(f"Planerat intervall: {interval_minutes(datetime.now(timezone.utc))} min. Appen läser samma sparade analys som Telegram; ny körning måste först sparas i GitHub. Uppdatera med knappen eller ladda om sidan.")
