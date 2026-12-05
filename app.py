import pandas as pd
import streamlit as st
from news_scanner import load_config
from news_ai_pilot import run_news_only, deduplicate_news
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

# Scheduled monitor heartbeat, independent of the interactive app scan.
import json
from pathlib import Path
try:
    events = json.loads(Path(__file__).with_name('news_latency.json').read_text())
    clock = datetime.now(timezone.utc)
    starts = sorted({datetime.fromisoformat(e['scan_started']) for e in events if e.get('event') == 'scan_started'})
    recent = [t for t in starts if timedelta(0) <= clock-t < timedelta(hours=1)]
    if starts:
        age = max(0, (clock-starts[-1]).total_seconds()/60)
        if age <= 7:
            st.success(f'🟢 Nyhetsradar: senaste registrerade start för {age:.1f} min sedan')
        else:
            st.warning(f'⚠️ Nyhetsradar försenad: senaste registrerade start för {age:.1f} min sedan')
        scheduled = sum(e.get('event') == 'scan_started' and e.get('trigger') == 'schedule' and timedelta(0) <= clock-datetime.fromisoformat(e['scan_started']) < timedelta(hours=1) for e in events)
        st.caption(f'Senaste 60 min: {len(recent)} registrerade starter (varav {scheduled} märkta schemakörningar). Mål: 12 starter/timme (Cloudflare och GitHub)')
        finished = [e for e in events if e.get('event') == 'scan_finished']
        if finished:
            st.caption(f"Senaste registrerade körtid: {finished[-1]['seconds']:.1f} sekunder.")
        st.caption('Status baseras på sparad GitHub-logg; pågående eller ej sparade körningar kan saknas.')
    else:
        st.warning('Driftstatus saknas – inga registrerade starter.')
except (OSError, ValueError, KeyError, TypeError):
    st.warning('Driftstatus kunde inte läsas.')



@st.cache_data(ttl=300, show_spinner=False)
def snapshot():
    return run_news_only(load_config())

if st.button('Uppdatera nyhetsradar'):
    snapshot.clear()
    st.rerun()
try:
    with st.spinner('Kontrollerar nyhetskällor'):
        result = snapshot()
except Exception as exc:
    st.error(f'Nyhetskontroll misslyckades: {type(exc).__name__}')
    result = dict(items=[], eligible_count=sum(c.get('segment_verified') is True for c in load_config()['companies']), failures=[('live','unavailable')], diagnostics=[])
from news_followup import load_state, stamp
try:
    stored = load_state()
except (ValueError, OSError):
    stored = {}
now = datetime.now(timezone.utc)
merged = {v['item']['id']:dict(v['item'],published=stamp(v['item']['published']),_stored=True) for v in stored.values() if not v.get('superseded_by')}
merged = {**{i['id']:i for i in result['items']}, **merged}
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
show_all = st.checkbox('Visa även bortfiltrerade nyheter', value=False)
if not show_all:
    active = [i for i in active if (i.get('news_score') or 0) >= 50 and i.get('direction') != 'Neutral']
result = dict(result,items=active)
config = load_config()
covered = sum(bool(c.get('feeds')) for c in config['companies'] if c.get('segment_verified') and c.get('segment') in ('Mid Cap', 'Small Cap', 'First North'))
a,b,c = st.columns(3)
a.metric('Nyheter · 24 h', len(result['items']))
mid_count = sum(c.get('segment') == 'Mid Cap' and c.get('segment_verified') for c in config['companies'])
small_count = sum(c.get('segment') == 'Small Cap' and c.get('segment_verified') for c in config['companies'])
first_count = sum(c.get('segment') == 'First North' and c.get('segment_verified') for c in config['companies'])
st.caption(f'Mid Cap: {mid_count} · Small Cap: {small_count} · First North: {first_count}')
b.metric('Positiva', sum(i.get('direction') == 'Positiv' for i in result['items']))
c.metric('Hög potential', sum(i.get('direction') == 'Positiv' and (i.get('news_score') or 0) >= 70 for i in result['items']))
st.caption(f"Bevakningslista: {result['eligible_count']} bolag · Gemensamma källor: {len(config.get('shared_feeds', []))} · Hög potential = positiv och minst 70 poäng, inte kursprognos.")
if not config.get('universe_complete'):
    st.caption('Fullständig nyhetstäckning är inte verifierad.')
if result['failures']:
    st.write('⚠️ Källfel: bevakningen är ofullständig.')
if not result['items']:
    st.write('Inga matchade nyheter vid senaste kontrollen.')
st.subheader('Marknadspuls')
st.caption('Senaste 24 timmarna: nyheter från 50 poäng, inklusive viktiga blandade besked. Poäng visar betydelse, inte sannolikhet för en kursrörelse.')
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
    with st.expander(f"{time_label} · :{marker}[▌] **{item['company']}** · {type_label} · {direction} · :{marker}[{score_label}]{source_label}", expanded=False):
        st.subheader(item['company'])
        st.markdown('**'+item['title']+'**')
        st.write({'Positiv':'🟢','Negativ':'🔴','Blandad':'🟡','Osäker':'🟠'}.get(item['direction'],'⚪') + ' ' + item['direction'])
        publication = stamp(item['published'])
        if item.get('publication_precision') == 'exact':
            publication_label = publication.astimezone(ZoneInfo('Europe/Stockholm')).strftime('%Y-%m-%d %H:%M') + ' svensk tid'
        else:
            publication_label = publication.date().isoformat() + ' (exakt tid ej verifierad)'
        st.caption(f"Publicerad: {publication_label} · {item['direction']} · Betydelse: {item['importance']}")
        is_v4 = item.get('analysis_version') == '4.0'
        if is_v4:
            st.write('**Bedömning:** ' + item.get('potential_label','AVVAKTA'))
            st.caption('Signal: '+signal_label+' · Tillförlitlighet: '+item.get('confidence','Ej bedömd'))
            metrics = item.get('decision_metrics') or {}
            cards = []
            if metrics.get('amount') is not None:
                cards.append((metrics.get('amount_label','Belopp'),f"{metrics['amount']/1e6:,.2f} M{metrics.get('currency','')}"))
            if metrics.get('duration_years'):
                cards.append(('Avtalstid',f"{metrics['duration_years']} år"))
            if metrics.get('annual_amount') is not None:
                cards.append(('Genomsnitt per år',f"{metrics['annual_amount']/1e6:,.2f} M{metrics.get('currency','')}"))
            if metrics.get('revenue_pct') is not None:
                cards.append(('Avtalsvärde / årsomsättning',f"{metrics['revenue_pct']:.2f} %"))
            if metrics.get('annual_revenue_pct') is not None:
                cards.append(('Genomsnitt per år / omsättning',f"{metrics['annual_revenue_pct']:.2f} %"))
            if metrics.get('market_cap_pct') is not None:
                cards.append(('Belopp / börsvärde',f"{metrics['market_cap_pct']:.2f} %"))
            if metrics.get('capital_release') is not None:
                cards.append(('Frigjort överskottskapital',f"{metrics['capital_release']/1e6:,.2f} M{metrics.get('capital_currency','')}"))
            if metrics.get('capital_to_market_cap_pct') is not None:
                cards.append(('Frigjort kapital / börsvärde',f"{metrics['capital_to_market_cap_pct']:.2f} %"))
            for offset in range(0,len(cards),2):
                cols = st.columns(2)
                for col,(label,value) in zip(cols,cards[offset:offset+2]):
                    col.metric(label,value)
            st.markdown('**Vad har hänt?**')
            for fact in item.get('decision_facts') or [item.get('summary_sv') or item['title']]:
                st.write('• '+fact)
            st.caption(item.get('decision_novelty',''))
            st.markdown('**Varför är det intressant?**')
            st.write(item.get('economic_case','Ingen säker ekonomisk slutsats.'))
            st.markdown('**Vad kan tala emot?**')
            st.write(item.get('risk','Kontrollera originalet.'))
            if item.get('decision_missing'):
                st.markdown('**Att kontrollera**')
                for gap in item['decision_missing']:
                    st.write('• '+gap)
            with st.expander('Analysunderlag och datakvalitet'):
                st.caption('Motor 4.0 · '+item.get('decision_basis','')+' · Poäng är inte en kursprognos.')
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
st.caption(f"Planerat intervall just nu: {interval_minutes(datetime.now(timezone.utc))} min. Schemalagd kontroll körs separat. Appens vy uppdateras vid omladdning eller knapptryckning.")
