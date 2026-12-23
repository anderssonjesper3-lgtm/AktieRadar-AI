"""Mobile-first, one full-width card per confirmed Telegram news event."""
from datetime import datetime,timezone,timedelta
from html import escape
from urllib.parse import urlsplit
import streamlit as st
from guard_v62 import blocked, limited, trade_risk, EXPLANATION
from signal_data_v51 import signal_rows,scan_status,panel_view,TZ
from news_presentation import number,local_time,pct

def trend_snapshot(state,now):
    from trend_view import history_snapshot,ranked
    from news_scanner import load_config
    asof=now.replace(minute=now.minute//15*15,second=0,microsecond=0)
    return {r['company']:r for r in ranked(load_config(),history_snapshot(),state,asof)}

def trend_html(trend):
    if not trend:return '<div class="radar-small">Trendunderlag saknas. Ingen flerdagarsprognos kan anges.</div>'
    m=trend['metrics']
    return '<div class="radar-grid">'+tile('Trendstyrka',str(trend['score'])+'/100')+tile('Trendstatus',trend['stage'])+'</div>'+line('Senaste 5 handelsdagar (utfall)',pct(m['ret5']))+line('Senaste 20 handelsdagar (utfall)',pct(m['ret20']))+f'<div class="radar-small">Dagsdata: {esc(m["date"])} · Experimentell trendbedömning, inte kursprognos.</div>'+''.join(f'<div class="radar-small">{esc(risk)}</div>' for risk in trend['risks'])

STYLE="""<style>
.stApp,[data-testid="stHeader"]{background:#0B1424;color:#F1F5F9}
.stApp p,.stApp label,.stApp h1,.stApp h2,.stApp h3{color:#F1F5F9}
[data-testid="stCaptionContainer"] p{color:#B9C9DB!important}
[data-testid="stMainBlockContainer"]{max-width:780px;padding-top:1.6rem;padding-bottom:3rem}
[data-testid="stMetric"]{background:#17263B;border:1px solid #294158;border-radius:12px;padding:12px}
[data-testid="stMetricValue"]{color:#26D9C7!important}
[data-testid="stExpander"] details{background:#111F30;border:1px solid #294158;border-radius:12px}
.stButton button,.stLinkButton a{background:#26D9C7;color:#0B1424;border:0;border-radius:10px}
.stButton button p,.stLinkButton a p{color:#0B1424;font-weight:650}
.radar-brand{display:flex;align-items:center;gap:12px;margin:6px 0 14px}
.radar-brand-name{font-size:clamp(23px,5vw,36px);font-weight:850;letter-spacing:.5px;color:#26D9C7;line-height:1.1}
.radar-sub{font-size:13px;color:#B9C9DB;margin-top:5px}
.radar-top{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0 22px}
.radar-tile,.radar-hero{background:#17263B;border-radius:12px;padding:16px;min-width:0}
.radar-label{font-size:12px;color:#B9C9DB;line-height:1.45;overflow-wrap:anywhere}
.radar-value{font-size:clamp(22px,5vw,30px);font-weight:780;line-height:1.25;color:#F1F5F9;margin-top:5px;overflow-wrap:anywhere}
.radar-card{background:#111F30;border:1px solid var(--accent);border-radius:19px;padding:clamp(17px,4vw,27px);margin:8px 0 4px;color:#F1F5F9;overflow-wrap:anywhere}
.radar-head{display:flex;justify-content:space-between;gap:10px;align-items:center;font-size:13px;color:#B9C9DB}
.radar-company{font-size:clamp(24px,5vw,32px);font-weight:800;line-height:1.2;margin:13px 0 5px}
.radar-title{color:#CBD5E1;font-size:15px;line-height:1.5;margin-bottom:20px}
.radar-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}
.radar-section{border-top:1px solid #294158;margin-top:20px;padding-top:17px}
.radar-section-title{font-size:11px;font-weight:750;letter-spacing:1.2px;color:#B9C9DB;margin-bottom:13px}
.radar-hero .radar-value{font-size:clamp(32px,8vw,48px)}
.radar-hero{margin-bottom:14px}
.radar-bar{height:6px;border-radius:10px;background:#294158;margin-top:10px;overflow:hidden}
.radar-bar-fill{height:100%;border-radius:10px;background:var(--accent)}
.radar-line{display:flex;justify-content:space-between;align-items:baseline;gap:14px;padding:8px 0;font-size:14px}
.radar-line span{color:#B9C9DB}.radar-line strong{color:#F1F5F9;text-align:right}
.radar-small{font-size:12px;color:#B9C9DB;margin-top:10px;line-height:1.5}
.radar-assessment{font-size:14px;color:#CBD5E1;line-height:1.6}
.radar-source{display:inline-block;color:#26D9C7!important;font-weight:650;font-size:14px;text-decoration:none;margin-top:15px}
.radar-empty{background:#111F30;border:1px solid #294158;padding:26px;border-radius:16px;color:#CBD5E1;line-height:1.6}
@media(max-width:480px){.radar-card{padding:17px}.radar-tile{padding:12px}.radar-grid{gap:10px}.radar-label{font-size:12px}.radar-value{font-size:23px}.radar-hero .radar-value{font-size:36px}}
.stApp [data-testid="stSidebar"],.stApp [data-testid="stForm"]{background:#111F30;color:#F8FAFC}
.stApp [data-testid="stForm"]{border:1px solid #58718C}
.stApp [data-testid="stExpander"] summary,.stApp [data-testid="stAlert"] [role="alert"]{background:#17263B!important;color:#F8FAFC!important}
.stApp [data-testid="stExpander"] summary:hover{background:#24405B!important}
.stApp [data-testid="stTextInput"] [data-baseweb="input"],.stApp [data-baseweb="select"]>div{background:#F8FAFC!important;border:1px solid #96AFC8!important;color:#0B1424!important}
.stApp [data-testid="stTextInput"] input,.stApp [data-baseweb="select"]>div *{background:#F8FAFC!important;color:#0B1424!important;-webkit-text-fill-color:#0B1424!important;caret-color:#0B1424;font-size:16px}
.stApp [data-testid="stTextInput"] input::placeholder{color:#52657A!important;-webkit-text-fill-color:#52657A!important;opacity:1}
.stApp [data-testid="stTextInput"] [data-baseweb="input"]:focus-within{outline:3px solid #26D9C7}
.stApp [data-testid="stFormSubmitButton"] button,.stApp .stButton button,.stApp .stLinkButton a{background:#5EEAD4!important;border:1px solid #5EEAD4!important;color:#07192A!important}
.stApp [data-testid="stFormSubmitButton"] button p,.stApp .stButton button p,.stApp .stLinkButton a p{color:#07192A!important;font-weight:750}
.stApp [data-testid="stFormSubmitButton"] button{min-height:44px}
.stApp [data-testid="stAlert"] p,.stApp [data-testid="stExpander"] summary p{color:#F8FAFC!important}
.stApp [data-testid="stCaptionContainer"] p{color:#D8E6F4!important;font-size:15px;line-height:1.5}
.stApp .radar-card .radar-label,.stApp .radar-card .radar-section-title,.stApp .radar-card .radar-small,.stApp .radar-card .radar-line span,.stApp .radar-head,.stApp .radar-sub{color:#D8E6F4;font-size:14px}
.stApp .radar-line,.stApp .radar-title,.stApp .radar-assessment{font-size:16px;flex-wrap:wrap;row-gap:3px}
.day65{background:#0A182A;border:1px solid #477085;border-radius:14px;padding:15px;margin:12px 0 15px;color:#F5FAFF;line-height:1.35;font-variant-numeric:tabular-nums}
.day65-title{font-size:20px;font-weight:750;color:#96F1E4}
.day65-from{font-size:16px;margin:4px 0 12px;color:#E0ECF9}
.day65-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:10px}
.day65-grid>div{background:#192F48;padding:10px;border-radius:10px;overflow-wrap:anywhere}
.day65-label{font-size:16px;color:#D2E4F6}
.day65-grid strong{display:block;color:#fff;font-size:clamp(23px,6.6vw,32px);font-weight:780;letter-spacing:-.6px}
.day65-grid b{color:#C1E8FF;font-size:19px}
.day65-note{font-size:16px;font-weight:650;color:#FFDA8A;margin-top:10px}
.manual-result{background:#142A41;border:1px solid #7192B3;border-left:5px solid #5EEAD4;border-radius:14px;color:#F8FAFC;padding:16px;font-size:16px;line-height:1.55;overflow-wrap:anywhere}
.manual-result .manual-title{font-size:18px;font-weight:750;color:#92F6E5}
.manual-result .manual-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(114px,1fr));gap:10px;margin:12px 0}
.manual-result .manual-stat{background:#0B1424;color:#D8E6F4;border-radius:10px;padding:10px;font-size:15px}
.manual-result .manual-stat strong{display:block;color:#FFFFFF;font-size:22px;line-height:1.3}
.manual-result .manual-note{color:#FFE28A;font-weight:650;margin-top:8px}
</style>"""
GREEN='#4ADE80'; RED='#FB7185'; YELLOW='#FACC15'; WHITE='#F1F5F9'; MUTED='#B9C9DB'
def esc(value):return escape(str(value if value is not None else '–'),quote=True)
def tone(value):
    s=str(value)
    return GREEN if s.startswith('+') else RED if s.startswith(('-', '−')) else WHITE
def tile(label,value,color=WHITE,bar=None):
    meter='' if bar is None else f'<div class="radar-bar"><div class="radar-bar-fill" style="width:{max(0,min(100,bar)):.2f}%"></div></div>'
    return f'<div><div class="radar-label">{esc(label)}</div><div class="radar-value" style="color:{color}">{esc(value)}</div>{meter}</div>'
def line(label,value):
    return f'<div class="radar-line"><span>{esc(label)}</span><strong>{esc(value)}</strong></div>'
def section(title,body):return f'<div class="radar-section"><div class="radar-section-title">{esc(title)}</div>{body}</div>'
def safe_url(url):
    try:
        p=urlsplit(str(url))
        return str(url) if p.scheme=='https' and p.hostname and not p.username and not p.password else ''
    except ValueError:return ''

def card_html(row,now,trend=None):
    if blocked(row['item']):
        item=row['item']
        url=safe_url(item.get('url'))
        link=f'<a class="radar-source" href="{esc(url)}" target="_blank" rel="noopener noreferrer">Originalnyhet ↗</a>' if url else ''
        return (f'<article class="radar-card" style="--accent:{YELLOW}">'
                f'<strong style="color:{YELLOW}">RÄTTELSE · Avvakta</strong>'
                f'<div class="radar-company">{esc(item.get("company"))}</div>'
                f'<div class="radar-title">{esc(item.get("title"))}</div>'
                f'{EXPLANATION} Bortse från tidigare orderpoäng, risknivå och kursprognos. {link}</article>')
    v=panel_view(row,now); item=row['item']; side=v['side']; sent_side=v.get('sent_side') or side
    accent=GREEN if sent_side=='BULL' else RED if sent_side=='BEAR' else YELLOW
    if limited(item):accent=YELLOW
    risk=v['risk_rows'][0][1]
    rc=RED if risk in ('Hög','Mycket hög') else YELLOW if risk in ('Förhöjd','Otillräckligt underlag','Ej bedömd') else WHITE
    score=v['score']; score_text=f'{score:g}/100' if number(score) else 'Ej bedömd'
    t=row['first_sent'].astimezone(TZ)
    date=t.strftime('%H:%M') if t.date()==now.astimezone(TZ).date() else t.strftime('%d/%m %H:%M')
    header=f'<div class="radar-head"><strong style="color:{accent}">● {esc(sent_side)}</strong><span>{esc(date)} · Telegram</span></div>'
    header+=f'<div class="radar-company">{esc(v["company"])}</div><div class="radar-title">{esc(v["title"])}</div>'
    header+='<div class="radar-grid">'+tile('Nyhetspoäng',score_text,accent,score if number(score) else None)+tile('Bolagsrisk',risk,rc)+'</div>'
    header+=line('Affärsrisk',trade_risk(item))
    if (number(v['sent_score']) and v['sent_score']!=score) or sent_side!=side:
        header+=f'<div class="radar-small">Vid första Telegram: {esc(sent_side)} · {esc(v["sent_score"])} poäng. Aktuell riktning: {esc(side)}.</div>'
    if len(row['sends'])>1:
        header+=f'<div class="radar-small">Senaste Telegramuppföljning: {esc(local_time(row["latest_sent"]))}</div>'
    from entry_view_v61 import entry_block
    frozen=(row['sends'][0][1].get('view') or {}).get('radar62')
    if v.get('radar64') and v['radar64'].get('route') in ('Stark','Explosiv') and sent_side=='BULL':
        header+=line('Explosivitet',str(v['radar64']['burst'])+'/100')
    elif frozen and sent_side=='BULL':
        from catalyst_v62 import lines as catalyst_lines
        heading='🚀 EXPLOSIV NYHET' if row['sends'][0][1].get('mode')=='EXPLOSIV NYHET' else 'REAKTION 6.2'
        header+=section(heading,''.join(line(k,value) for k,value in catalyst_lines(frozen)))
    from zone_ui_v63 import entry_lines
    body=header+section('INGÅNG',''.join(line(k,value) for k,value in entry_lines(row,now)))+entry_block(row,now)
    if v.get('radar64') and v['radar64'].get('route') in ('Stark','Explosiv') and sent_side=='BULL':
        body+=section('MARKNADENS REAKTION',''.join(line(k,value) for k,value in v['market_rows']))
        body+=section('EKONOMISK PÅVERKAN',''.join(line(k,value) for k,value in v['financial_rows']))
        return f'<article class="radar-card" style="--accent:{accent}">{body}</article>'
    history=v['history_v55'];best=history['best']
    individual=v['individual_v56'];main=individual['main']
    forecast=''
    if main:
        forecast='<div class="radar-hero">'+tile('Individuell uppskattning · '+main['label'],main['value'],tone(main['value']))+f'<div class="radar-small">{esc(individual["status"])} · spann {esc(main["interval"])} · effektivt n={esc(main["effective_n"])} · {esc(main["quality"])} · samma nyhetstyp n={esc(main["same_type_n"])}</div></div>'
    else:forecast='<div class="radar-small">'+esc(individual['status'])+'</div>'
    if main:forecast+='<div class="radar-small">Invägda jämförelsemått: '+esc(main['used_text'])+'</div>'
    if individual.get('conflict'):forecast+='<div class="radar-small">Modellens uppskattning går emot nyhetens signalriktning.</div>'
    for h in individual['rows']:
        forecast+=line(h['label'],h['value'])+f'<div class="radar-small">Intervall {esc(h["interval"])} · n={esc(h["n"])} · {esc(h["basis"])}'+(' · momentum invägt' if h['phase']=='momentum' else '')+'</div>'
    if individual.get('momentum_status'):forecast+='<div class="radar-small">'+esc(individual['momentum_status'])+'</div>'
    if individual.get('retrospective'):forecast+='<div class="radar-small">Individuell uppskattning beräknad i efterhand.</div>'
    forecast+='<div class="radar-small"><strong>Historisk referens 5.5</strong></div>'
    if best and not main:
        forecast+='<div class="radar-hero">'+tile('Historisk median vid periodslut',best['close_text'],tone(best['close_text']))+f'<div class="radar-small">{esc(best["label"])} · {esc(best["n"])} jämförelser · ej validerad</div></div>'
    else:forecast+='<div class="radar-small">'+esc(history['status'])+'</div>'
    if history.get('retrospective'):forecast+='<div class="radar-small">Historisk referens beräknad i efterhand · inte ursprunglig prognos.</div>'
    for h in (history['rows'] if not main else [h for h in history['rows'] if h['horizon']==main['horizon']]):
        forecast+=line(h['label'],h['close_text'])
        forecast+=f'<div class="radar-small">{esc(h["status"])} · n={esc(h["n"])} · {esc(h["direction_text"])} slutade i signalriktning · ≥2 %: {esc(h["hit2_text"])} · intervall {esc(h["interval"])}<br>{esc(h["method"])} · {esc(h["basis"])}</div>'
        if h['market_median'] is not None:
            forecast+=f'<div class="radar-small">Indexjusterat {esc(h["market_text"])} · max {esc(h["max_text"])} · motrörelse {esc(h["adverse_text"])}</div>'
    for h in v['multi_horizon']:
        if h.get('source') in ('5.3','5.0 reserv') and 'potential' in h:
            forecast+=line(h['label']+' · separat modell',h['potential'])+f'<div class="radar-small">Maximal rörelse · slut {esc(h["close"])} · {esc(h["status"])}</div>'
    reaction=v['reaction_details']
    reaction_html='<div class="radar-grid">'+tile('Historisk kurspotential · hög risk' if reaction.get('risk_reference') else 'Total kurspotential · intradag',reaction['total'],tone(reaction['total']))+tile('Kvar vid radarns mätning · 5.7',reaction['remaining'],tone(reaction['remaining']))+'</div>'
    reaction_html+='<div class="radar-small">Reaktionskurva med risknivå visas direkt under nyhetskortet.</div>'
    reaction_html+=line(reaction['risk_label'],reaction['risk'])
    reaction_html+=''.join(line(k,value) for k,value in reaction['rows'])
    reaction_html+='<div class="radar-small">'+esc(reaction['explanation'])+(' · Beräknad i efterhand.' if reaction['retrospective'] else '')+'</div>'
    body+=section('KURSPROGNOS 5.7',reaction_html+'<div class="radar-small"><strong>Individuella periodprognoser 5.6</strong></div>'+forecast+'<div class="radar-small">Individuell modelluppskattning och separat historisk median vid periodslut, inte maximal rörelse eller garanterad kurs. Endast jämförbar historik före nyheten. Kursobservationer nedan är separat utfall.</div>')
    body+=section('LÄNGRE TRENDPOTENTIAL · 2–20 BÖRSDAGAR',trend_html(trend))
    finance=[(k,value) for k,value in v['financial_rows'] if not k.startswith('Valutakurs')]
    if finance:body+=section('EKONOMISK PÅVERKAN',''.join(line(k,value) for k,value in finance))
    else:body+=section('EKONOMISK PÅVERKAN','<div class="radar-small">Inga kvantifierade ekonomiska nyckeltal i underlaget.</div>')
    market=dict(v['market_rows'])
    reaction=market.get('Kursreaktion','–'); volume=market.get('Relativ volym','–')
    mk='<div class="radar-grid">'+tile('Kursreaktion',reaction,tone(reaction))+tile('Relativ volym',volume)+'</div>'
    for k in ('Senast observerad kurs','Öppningsgap'):
        if k in market:mk+=line(k,market[k])
    mk+=f'<div class="radar-small">{esc(market.get("Kursdata","Inväntar kursobservation"))}</div>'
    body+=section('MARKNADENS REAKTION',mk)
    body+=section('BEDÖMNING',f'<div class="radar-assessment">{esc(v["impact_short"])}</div>')
    if v['risk_short'] and v['risk_short']!=v['impact_short']:
        body+=f'<div class="radar-small">Risk: {esc(v["risk_short"])}</div>'
    url=safe_url(v['url'])
    if url:body+=f'<a class="radar-source" href="{esc(url)}" target="_blank" rel="noopener noreferrer">Originalnyhet ↗</a>'
    return f'<article class="radar-card" style="--accent:{accent}">{body}</article>'

def render_panel(state,events,source,now=None):
    now=now or datetime.now(timezone.utc)
    rows=signal_rows(state,now)
    today=now.astimezone(TZ).date()
    # Count distinct news events, not duplicate notifications or momentum updates.
    count=sum(any(t.astimezone(TZ).date()==today for t,_ in r['sends']) for r in rows)
    last=scan_status(events,now)
    live=bool(last and timedelta(0)<=now-last<=timedelta(minutes=7) and source.startswith('GitHub'))
    label='Radar aktiv' if live else 'Radarstatus: kontrollera aktualitet'
    status=f'<div style="font-size:13px;color:{GREEN if live else YELLOW};font-weight:650">● {esc(label)}</div>'
    status+=f'<div class="radar-small">{count} idag · Skannad {last.astimezone(TZ).strftime("%H:%M") if last else "–"}</div>'
    st.markdown(status,unsafe_allow_html=True)
    st.caption('Telegram · 24 timmar · fördröjda kurser')
    if not rows:
        st.markdown('<div class="radar-empty">Inga bekräftade Telegramnyheter under de senaste 24 timmarna. Nya signaler visas här när Telegram har bekräftat utskicket.</div>',unsafe_allow_html=True)
        return
    try:
        trends=trend_snapshot(state,now)
    except Exception:
        trends={}
    from manual_v62 import render_manual
    for row in rows:
        from zone_ui_v63 import brief, details, refresh_reference
        from entry_view_v61 import quotes
        item=row['item']
        snap=row['sends'][0][1]
        decision=(snap.get('view') or {}).get('signal68')
        if decision:
            from shadow_ui_v68 import card as render68,books,load
            try:history=load(books()[:2])
            except (OSError,ValueError):history=[]
            saved=next((x for x in history if x.get('sent68')==snap['sent_at'] and x['company']==decision['company']),None)
            render68(st,saved or dict(decision,sent=snap['sent_at'],sent68=snap['sent_at'],telegram68=snap['text']),history)
            continue
        if not blocked(item):refresh_reference(row,now,quotes)
        # Reserve the top of the card before handling the form in this same rerun.
        card=st.empty()
        row['inline65']=True
        render_manual(row,now)
        card.markdown(card_html(row,now) if blocked(item) else brief(row,now),unsafe_allow_html=True)
        if blocked(item):continue
        v=panel_view(row,now)
        with st.expander('Analysdetaljer · '+v['company']):
            details(row)
            st.markdown(card_html(row,now,trends.get(item.get('company'))),unsafe_allow_html=True)
            if not v.get('radar64'):
                from reaction_curve_v57 import render_reaction_curve
                try:render_reaction_curve(item,now)
                except Exception:st.caption('Reaktionskurvan kunde inte visas.')
            st.caption('Publicerad: '+local_time(item.get('published'),item.get('publication_precision')=='exact')+' · '+v['kind']+' · '+v['confidence'])
            if len(v['risk_rows'])>1:st.write(v['risk_rows'][1][1])
            for k,val in v['market_rows']:st.write(k+': '+val)
            if not v.get('radar64'):
                for k,val in (item.get('score_components') or {}).items():st.write(str(k)+': '+str(val))
            for gap in v['missing']:st.write(gap)
            for t,snap in row['sends']:
                if snap.get('text'):
                    st.caption('Bekräftat Telegram '+local_time(t))
                    st.text(snap['text'])
        st.write('')
