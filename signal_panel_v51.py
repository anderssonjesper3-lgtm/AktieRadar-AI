"""Mobile-first, one full-width card per confirmed Telegram news event."""
from datetime import datetime,timezone,timedelta
from html import escape
from urllib.parse import urlsplit
import streamlit as st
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
    v=panel_view(row,now); item=row['item']; side=v['side']; sent_side=v.get('sent_side') or side
    accent=GREEN if sent_side=='BULL' else RED if sent_side=='BEAR' else YELLOW
    risk=v['risk_rows'][0][1]
    rc=RED if risk in ('Hög','Mycket hög') else YELLOW if risk in ('Förhöjd','Otillräckligt underlag','Ej bedömd') else WHITE
    score=v['score']; score_text=f'{score:g}/100' if number(score) else 'Ej bedömd'
    t=row['first_sent'].astimezone(TZ)
    date=t.strftime('%H:%M') if t.date()==now.astimezone(TZ).date() else t.strftime('%d/%m %H:%M')
    header=f'<div class="radar-head"><strong style="color:{accent}">● {esc(sent_side)}</strong><span>{esc(date)} · Telegram</span></div>'
    header+=f'<div class="radar-company">{esc(v["company"])}</div><div class="radar-title">{esc(v["title"])}</div>'
    header+='<div class="radar-grid">'+tile('Nyhetspoäng',score_text,accent,score if number(score) else None)+tile('Risknivå',risk,rc)+'</div>'
    if (number(v['sent_score']) and v['sent_score']!=score) or sent_side!=side:
        header+=f'<div class="radar-small">Vid första Telegram: {esc(sent_side)} · {esc(v["sent_score"])} poäng. Aktuell riktning: {esc(side)}.</div>'
    if len(row['sends'])>1:
        header+=f'<div class="radar-small">Senaste Telegramuppföljning: {esc(local_time(row["latest_sent"]))}</div>'
    if v['forecast_prediction']:
        p=v['forecast_rows']
        hero=f'<div class="radar-hero">{tile(p[2][0]+" efter möjlig entré",p[2][1],tone(p[2][1]))}<div class="radar-small">{esc(p[3][0])}: {esc(p[3][1])}</div></div>'
        hero+='<div class="radar-grid">'+tile(*p[0],GREEN if side=='BULL' else RED)+tile(*p[1],RED if side=='BULL' else GREEN)+'</div>'
        hero+=f'<div class="radar-small">{esc(p[4][0])}: {esc(p[4][1])} · {esc(p[5][1])}<br>Hypotetisk entréproxy, inte livekurs.</div>'
    else:
        hero=f'<div class="radar-hero"><strong>{esc(v["forecast_status"])}</strong>'
        for k,value in v['forecast_rows']:hero+=f'<div class="radar-small">{esc(k)}: {esc(value)}</div>'
        hero+='</div>'
    body=header+section('KURSPROGNOS · 60 MIN',hero)
    if not v['forecast_prediction']:
        f=item.get('forecast_v50') or {}
        from news_presentation import compact_view
        from forecast_v50 import stamp
        from datetime import timedelta
        candidates=[f]+[(snap.get('view') or {}).get('forecast_v50') or {} for _,snap in row['sends']]
        for old in sorted(candidates,key=lambda x:str(x.get('at','')),reverse=True):
            at=stamp(old.get('at'))
            if not at or at>now:continue
            original=compact_view(dict(item,forecast_v50=old),now=at)
            if original['forecast_prediction']:
                body+=section('SENAST GILTIGA PROGNOS · HISTORISK', ''.join(line(k,value) for k,value in original['forecast_rows'])+'<div class="radar-small">Inte aktuell eller kvarvarande potential.</div>')
                break
    if item.get('forecast_v54'):
        body=header
        forecast=''
        for h in v['multi_horizon']:
            if 'potential' in h:
                forecast+=line(h['label'],h['potential']+' · '+h['chance'])
                forecast+=f'<div class="radar-small">{esc(h["status"])} · {esc(h["source"])} · {esc(h["at"])} · {esc(h["basis"])}<br>Motgång {esc(h["adverse"])} · slut {esc(h["close"])} · intervall {esc(h["interval"])} · n={esc(h["n"])} · validering {esc(h["validation_n"])}</div>'
            else:forecast+=line(h['label'],h['status'])+f'<div class="radar-small">Underlag: {esc(h["cases"])} fall</div>'
        body+=section('KURSPROGNOS 5.4 · POTENTIAL / CHANS 2 % I SIGNALRIKTNINGEN',forecast+'<div class="radar-small">Median maximal rörelse, inte förväntad avkastning. Simulerad entré, ej livekurs.</div>')
    body+=section('LÄNGRE TRENDPOTENTIAL · 2–20 BÖRSDAGAR',trend_html(trend))
    body+=section('SMART EXIT · KONTEXT',f'<div class="radar-small">{esc(v["exit_context"])}</div>')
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
    status+='<div class="radar-top"><div class="radar-tile">'+tile('Telegramnyheter idag',count)+'</div><div class="radar-tile">'+tile('Senaste skanning',last.astimezone(TZ).strftime('%H:%M') if last else '–')+'</div></div>'
    st.markdown(status,unsafe_allow_html=True)
    st.subheader('Senaste signaler')
    st.caption('Bekräftade Telegramnyheter · senaste 24 timmarna')
    if not rows:
        st.markdown('<div class="radar-empty">Inga bekräftade Telegramnyheter under de senaste 24 timmarna. Nya signaler visas här när Telegram har bekräftat utskicket.</div>',unsafe_allow_html=True)
        return
    try:
        trends=trend_snapshot(state,now)
    except Exception:
        trends={}
    for row in rows:
        st.markdown(card_html(row,now,trends.get(row['item'].get('company'))),unsafe_allow_html=True)
        v=panel_view(row,now);item=row['item']
        with st.expander('Analysdetaljer · '+v['company']):
            st.caption('Publicerad: '+local_time(item.get('published'),item.get('publication_precision')=='exact')+' · '+v['kind']+' · '+v['confidence'])
            if len(v['risk_rows'])>1:st.write(v['risk_rows'][1][1])
            for k,val in v['market_rows']:st.write(k+': '+val)
            for k,val in (item.get('score_components') or {}).items():st.write(str(k)+': '+str(val))
            for gap in v['missing']:st.write(gap)
            for t,snap in row['sends']:
                if snap.get('text'):
                    st.caption('Bekräftat Telegram '+local_time(t))
                    st.text(snap['text'])
        st.write('')
