"""Streamlit-only quote refresh. No outbound messages or order placement."""
from datetime import datetime,timezone
import json
from urllib.request import urlopen
import streamlit as st
from entry_v61 import stamp,session,reprice,snapshot,WAITS
from learn_v59 import bars_for,read
from news_presentation import pct,price

@st.cache_data(ttl=55,show_spinner=False,max_entries=64)
def quotes(symbol):
    import yfinance as yf
    frame=yf.Ticker(symbol).history(period='1d',interval='1m',auto_adjust=False,timeout=4)
    return bars_for(frame)

def entry_block(row,now):
    from signal_panel_v51 import tile,line,section,esc,WHITE,MUTED
    view=row['sends'][0][1].get('view') or {}
    f,a=snapshot(view)
    if not a:return ''
    if view.get('radar64'):
        from manual_v62 import pause
        reason=pause(row['item'],view)
        if reason:return section('UPPFÖLJNING',esc(reason))
    bars=[]
    t=stamp(a.get('entry_at'))
    local=stamp(now)
    error=False
    if t and t.date()==local.date() and t<=local and session(local) and f.get('ticker') and not a.get('hold'):
        try:bars=quotes(f['ticker'])
        except Exception:error=True
    v=reprice(view,bars,now)
    current=v.get('current')
    def display(p):return price(round(p,2 if p>=10 else 4 if p>=.1 else 6))
    def score(p):return '–' if p is None else str(p)+'/100'
    block='<div class="radar-grid">'+tile('Entré vid Telegram',score(v['original']),WHITE,v['original'])+tile('Aktuell poäng',score(current),WHITE if current is not None else MUTED,current)+'</div>'
    if 'price' in v:
        block+=line('Kurs kl. '+v['asof'].strftime('%H:%M'),display(v['price'])+' · '+str(v['age'])+' min gammal')
    if 'base' in v:
        block+=line('Modellstart kl. '+v['base_at'].strftime('%H:%M'),display(v['base'])+' · sedan dess '+pct(v['move']))
        block+=line('Kvar till modellens nivå',pct(v['remaining'])+' · '+display(v['target']))
    status='Kurskälla otillgänglig' if error else v['status']
    if status.startswith('Ingen fryst entréprognos'):
        return section('AUTOMATISK ENTRÉ', '<div class="radar-small">Entrépoäng saknas för den här nyheten.</div>')
    block+='<div class="radar-small">'+esc(status)+' · Fördröjda minutkurser. Poängen kan sjunka eller återhämta sig upp till originalpoängen.</div>'
    return section('UPPFÖLJNING · INTRADAG',block)

@st.cache_data(ttl=120,show_spinner=False)
def ledger():
    try:
        url='https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/forecast_audit_v59.json?t='+str(int(datetime.now().timestamp()))
        with urlopen(url,timeout=6) as response:return json.load(response),'GitHub'
    except Exception:return read('forecast_audit_v59.json',{}),'Lokal reservkopia'

def render_paper():
    st.header('Simulerade affärer')
    st.caption('BULL · över 70 entrépoäng vid första Telegram · lika stort belopp per affär')
    data,source=ledger()
    updated=stamp(data.get('paper_at'))
    if updated is None:
        st.info('Väntar på första körningen av simuleringen.')
        return
    st.caption(source+' · uppdaterad '+updated.strftime('%d/%m %H:%M')+' · uppföljning efter börsstängning')
    rows=sorted(data.get('paper61',{}).values(),key=lambda x:x['sent'],reverse=True)
    if not rows:
        st.info('Inga första Telegram med över 70 frysta entrépoäng för BULL ännu.')
    else:
        cost=st.number_input('Antagen total kostnad per affär (%)',min_value=0.,max_value=10.,value=0.,step=.1,format='%.2f')
        st.caption('Kostnaden dras av i procentenheter och kan inkludera spread och courtage.')
        paired=st.checkbox('Jämför endast signaler med alla tre entrétider',value=True)
        summary=[]
        for wait in WAITS:
            fills=[x['fills'][str(wait)] for x in rows if str(wait) in x['fills'] and (not paired or len(x['fills'])==3)]
            n=len(fills)
            summary.append({'Köp':f'+{wait} min','Antal':n,
                'Vinst':f"{sum(f['ret']>cost for f in fills)/n:.0%}" if n else '–',
                'Snitt':pct(sum(f['ret'] for f in fills)/n-cost) if n else '–',
                'Nådde +2 %':f"{sum(f['high']-cost>=2 for f in fills)}/{n}" if n else '–'})
        st.dataframe(summary,hide_index=True)
        st.subheader('Alla kvalificerade signaler')
        for x in rows:
            with st.expander(x['company']+' · '+stamp(x['sent']).strftime('%d/%m %H:%M:%S')+f" · {x['score']} p"):
                st.caption(x['status'])
                for w,f in sorted(x['fills'].items()):
                    st.write(f"+{w} min · {stamp(f['at']):%H:%M} · {price(f['price'])} → {price(f['exit'])} kl. {stamp(f['end']):%H:%M}")
                    st.caption(f"Utfall {pct(f['ret']-cost)} · högst {pct(f['high']-cost)} · lägst {pct(f['low']-cost)}")
    st.caption('Köp simuleras vid öppningspriset för första handlade hela minut som börjar tidigast 1, 2 eller 3 minuter efter Telegrambekräftelsen. Före öppning kan alla få samma kurs. Avslut vid sista handlade minut nära stängning. Saknade kurser räknas inte som affärer. Ingen faktisk order eller garanti för avslut.')
