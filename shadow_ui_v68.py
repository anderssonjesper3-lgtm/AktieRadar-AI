"""Private viewing of 6.8 decisions. No Telegram transport or broker access."""
from pathlib import Path
from statistics import mean,median
from html import escape
import json
from datetime import datetime,timezone,timedelta
from news_presentation import pct as fmt,price
from shadow_v68 import SELECT, PREFIX, pct, stamp, MIN, end
from day_v65 import regular
from radar_v68 import preview, WEIGHTS

GOLD='#FBD46E'
MINT='#56E5CC'
LILAC='#C3AEFF'

def books():
    return sorted(Path(__file__).parent.glob(PREFIX+'????-??.json'),reverse=True)

def load(paths):
    rows=[]
    for p in paths:
        rows.extend(json.loads(p.read_text(encoding='utf8')).values())
    return sorted(rows,key=lambda c:c['published'],reverse=True)

def when(t):
    return stamp(t).strftime('%d/%m %H:%M')

def move(c):
    o=c.get('out') or {}
    return pct(o.get('high'),o.get('open') if c['phase']=='pre' else c.get('ref'))

def error(c):
    if not c.get('out') or not c.get('first') or not c.get('ref'):return None
    return abs(pct(c['out']['close'],c['ref'])-c['first']['close'][1])

def missed(c,threshold):
    return not c.get('sent') and (move(c) or 0)>=threshold

def match(c,mode,threshold):
    o=c.get('out') or {};old=o.get('old')
    if mode=='Missade uppgångar':return missed(c,threshold)
    if mode=='Träffsäkra prognoser':return not c['replay'] and error(c) is not None and error(c)<=1
    if mode=='Felaktiga signaler':return bool(old and old['close']<old['price'])
    if mode=='Alla signaler':return c.get('sent') or c['route'] in SELECT
    return True

import streamlit as st
from monitor_v69 import read, ROOT, PREFIX as DAY_PREFIX

@st.cache_data(ttl=90,show_spinner=False,max_entries=100)
def chart_bars(ticker,interval):
    from learn_v59 import bars_for
    import yfinance as yf
    frame=yf.Ticker(ticker).history(period='1d' if interval==1 else '5d',
        interval=str(interval)+'m',auto_adjust=False,prepost=True,timeout=4)
    return bars_for(frame)

def chart_data(c,series=None):
    """Display only. Do not write quotes to forecasts, scoring or alerts."""
    from zone_v63 import ref_before
    start=stamp(c['start'])
    now=datetime.now(start.tzinfo)
    stop=end(start)
    until=min(now,stop)
    if series is None:
        candidates=read(ROOT/(DAY_PREFIX+str(start.date())+'.json')).values()
        series=next((v for v in candidates if all(v['meta'].get(k)==c.get(k)
                    for k in ('ticker','published','company','title'))),{})
    ref=c.get('ref') or (series.get('meta') or {}).get('ref')
    points={}
    for rows in (c.get('samples'),c.get('line'),series.get('line')):
        for t,p in rows or []:
            u=stamp(t)
            if u and start<u<=until and p and p>0:points[u]=p
    ticker=c.get('ticker') or (series.get('meta') or {}).get('ticker')
    if ticker and start<=now and now-start<6*timedelta(days=1):
        for interval in (1,5,15):
            if ref and points and until-max(points)<=20*MIN:break
            if interval==1 and now.date()!=start.date():continue
            try:bars=chart_bars(ticker,interval)
            except Exception:continue
            if not ref:
                regular_bars=[b for b in bars if b['t'].hour>=9 and b['t']+interval*MIN<=end(b['t'])]
                ref=ref_before(stamp(c['published']),regular_bars,interval,max_age=10).get('ref')
            for b in bars:
                u=b['t']+interval*MIN
                if b['t'].second==0 and b['t'].minute%interval==0 and start<=b['t'] and u<=until and b['volume']>0 and b['close']>0:
                    points.setdefault(u,b['close'])
    return dict(c,ref=ref,line=[[u.isoformat(),points[u]] for u in sorted(points)],samples=[])

def quote_note(fig,c,axis_time=None):
    rows=c['line']
    if not rows:
        st.caption('Inga bekräftade avslut efter nyheten ännu.')
        return
    t,p=rows[-1]
    last=stamp(t)
    st.caption('Senaste avslut i grafen '+when(t)+' · '+price(round(p,4))+' · fördröjda kurser (1, 5 eller 15 min)')
    if min(datetime.now(last.tzinfo),end(last))-last>20*MIN:
        st.warning('Kursserien är ofullständig. Det saknas avslut för de senaste 20 minuterna av mätperioden.')
    if not c.get('ref'):
        st.caption('Referenskurs saknas. Läs faktisk kurs i kronor till vänster och prognos i procent till höger.')
        fig.add_scatter(name='Kurs (kr)',x=[axis_time(stamp(t)) if axis_time else stamp(t).strftime('%Y-%m-%d %H:%M:%S') for t,p in rows],
            y=[p for t,p in rows],yaxis='y2',mode='lines+markers',line=dict(color=MINT),marker=dict(size=4))
        fig.update_layout(yaxis2=dict(overlaying='y',side='left',ticksuffix=' kr',showgrid=False))

def graph(c):
    import plotly.graph_objects as go
    fig=go.Figure()
    base=c.get('ref')
    def line(label,xy,color,dash='solid'):
        fig.add_scatter(name=label,x=[stamp(t).strftime('%Y-%m-%d %H:%M:%S') for t,p in xy],
            y=[p for t,p in xy],line=dict(color=color,dash=dash,width=2.5),marker=dict(size=4),
            mode='lines+markers' if len(xy)<16 else 'lines',
            hovertemplate='%{x|%H:%M} · %{y:+.2f}%<extra>%{fullData.name}</extra>')
    for m,label,color in [(c.get('first'),'Efterberäkning' if c['replay'] else 'Första',GOLD),
                          (c.get('later'),'Uppdaterad',LILAC)]:
        if not m:continue
        factor=m['price']/base if m.get('price') and base else 1
        xy=[(m.get('at',c['start']),100*(factor-1))]
        xy.extend((t,factor*(100+y[1])-100) for t,y in m['path'])
        line(label,xy,color,'dash')
    bars=c.get('line') or c.get('samples')
    if bars and base:line('Utfall' if c.get('out') else 'Mätpunkter',[(t,pct(p,base)) for t,p in bars],MINT)
    fig.update_layout(height=260,margin=dict(l=4,r=4,t=12,b=0),paper_bgcolor='#111F32',
        plot_bgcolor='#111F32',font=dict(color='#D6E4F3',size=11),legend=dict(orientation='h',y=-.16),
        xaxis=dict(type='date',tickformat='%H:%M',nticks=5,showgrid=False),
        yaxis=dict(ticksuffix='%',gridcolor='#2B3C52',side='right',nticks=5),separators=', ')
    return fig

def card(st,c,rows):
    from signal_panel_v51 import tile,safe_url
    route=c['route']
    color=GOLD if route=='Explosiv' else MINT if route=='Stark' else LILAC
    score=lambda v: str(v)+'/100' if v is not None else '–'
    badge='Explosiv bevakning' if route=='Explosiv' else route
    html=(f'<article class="radar-card" style="--accent:{color}"><div class="radar-head">'
          f'<strong>{badge} · {when(c["published"])}</strong><span>6.8</span></div>'
          '<div class="radar-company">'+escape(c['company'])+'</div><div class="radar-title">'+
          escape(c['title'])+'</div><div class="radar-grid">'+tile('Nyhet',score(c['news']),MINT)+
          tile('Rörelsepotential',score(c['move']),GOLD)+tile('Entré vid analys',score(c['entry']),LILAC)+
          tile('Risk',c['risk'],'#FF9F9F' if c['restricted'] else '#E4EEFF')+'</div></article>')
    st.markdown(html,unsafe_allow_html=True)
    st.caption(c['kind']+' · '+str(c['segment'] or 'Okänt segment')+
               (' · Telegram '+when(c['sent']) if c.get('sent') else ' · Inget Telegram')+
               (' · Efterberäkning' if c['replay'] else ' · Sparad '+when(c['at'])))
    rise=c.get('observed_rise')
    if rise:
        st.info('Uppmätt '+fmt(rise['move'])+' från referenskursen kl. '+when(rise['quote'])+
                ' · registrerat '+when(rise['checked'])+'. Detta är en kursobservation, inte en tidig signal.')
    if c['replay']:st.caption('Beslutet återskapades i efterhand och räknas inte i framåttestet.')
    if c['restricted']:st.warning('Endast bevakning. Ingen entrésignal. Eventuell kurva är ett scenario baserat på positiva jämförelsefall.')
    for warning in c['warnings'][:3]:st.caption('⚠ '+warning)
    c=chart_data(c)
    m=c.get('first');o=c.get('out') or {};ref=c.get('ref')
    if m or o:
        st.markdown('**Från nyhet till stängning**')
        if ref:st.caption('Referens före nyhet · '+price(round(ref,4)))
        def level(x):
            return fmt(x)+(' · '+price(round(ref*(1+x/100),4)) if ref else '') if x is not None else '–'
        results=[]
        for k,key in [('Stängning','close'),('Topp','high'),('Botten','low')]:
            value={'close':m['close'][1],'high':m['peak'],'low':m['down']}[key] if m else None
            results.append({'Kurs':k,'Scenario' if c['restricted'] else 'Prognos':level(value),'Utfall':level(pct(o.get(key),ref))})
        st.dataframe(results,hide_index=True)
    if m:
        st.caption(f"{m['n']} fall · {m['near']} liknande · Mitten 50 % vid stängning "+fmt(m['close'][0])+' till '+fmt(m['close'][2]))
        dip=m.get('dip') or {}
        if dip.get('sample'):
            st.caption(f"Rekyl ≥2 % i {dip['n']} av {dip['sample']} jämförelser"+
                       (' · typisk rekyl '+fmt(dip['draw']) if 'draw' in dip else ''))
    else:st.caption('Ingen tillräckligt underbyggd prognos för den här händelsen.')
    fig=graph(c)
    quote_note(fig,c)
    if fig.data:
        st.plotly_chart(fig,config={'displayModeBar':False,'scrollZoom':False})
        if ref:st.caption('Alla kurvor i procent från samma referens. Streckade linjer förbinder medianer. Turkos visar observerade avslut.')
    if o:
        st.caption('Sista minutavslut '+when(o['last'])+' · '+str(o['n'])+' handlade minuter'+
                   (' · Från öppning till topp '+fmt(pct(o['high'],o['open'])) if o.get('open') else ''))
    elif c.get('quote'):
        t,p,vol=c['quote']
        st.caption('Senaste sparade mätpunkt '+when(t)+' · '+price(round(p,4))+
                   (' · Volym %.2f×'%vol if vol else ''))
    if m and ref and not o:
        last=c.get('later') or m
        source=last.get('price',ref)
        quote=(c.get('quote') or [None,None])[1]
        if last.get('recorded'):
            st.caption('Omräknad '+when(last['recorded'])+' från kurs kl. '+when(last['at'])+
                       ' · ny slutnivå '+price(round(source*(1+last['close'][1]/100),4)))
        manual=st.number_input('Jämför med egen kurs i kr (valfritt)',min_value=0.,value=0.,step=.01,
                               format='%.4f',key='price68'+c['published']+c['company']+c['title'])
        p=manual or quote
        if p:
            st.write('Avstånd från '+('egen kurs' if manual else 'mätpunkten')+' till beräknad stängning **'+
                     fmt(pct(source*(1+last['close'][1]/100),p))+'** · till topp '+fmt(pct(source*(1+last['peak']/100),p)))
            st.caption('Prisjämförelse. Toppen kan redan ha passerats. Ingen ny prognos från manuell kurs.')
    if c.get('trend'):
        with st.expander('Trend · upp till tre handelsdagar',expanded=True):
            trend=c['trend'];prev=None
            for b in trend:
                st.write(b['day']+' · '+price(round(b['close'],4))+' · '+fmt(pct(b['close'],ref))+
                         (' · återhämtning' if b['reclaim'] else ''))
                st.caption('Stängning i dagsspannet '+(str(b['strength'])+' %' if b['strength'] is not None else '–')+
                           ' · Volym '+str(round(b['volume']))+
                           (' · '+('höll' if b['low']>=prev['low'] else 'bröt')+' föregående botten' if prev else ''))
                if b.get('relative') is not None:st.caption(f"Volym {b['relative']:.2f}× bolagets tidigare median")
                forecast=b.get('next')
                if forecast:
                    st.caption('Nästa handelsdag · median '+fmt(forecast['median'])+' · mitten 50 % '+
                               fmt(forecast['low'])+' till '+fmt(forecast['high'])+' · '+str(forecast['n'])+
                               ' äldre dagar med liknande kursrörelse och stängning i dagsspannet')
                else:st.caption('För få jämförbara heldagar för en trendprognos.')
                prev=b
            st.caption('Första dagen avser bara tiden efter nyheten. Återhämtning kräver minst 2 % ned och 2 % upp från botten.')
    related=[b for b in rows if b['company']==c['company'] and c['published']<b['published']
             and (stamp(b['published'])-stamp(c['published'])).days<=6]
    if related:
        with st.expander('Senare nyheter om bolaget'):
            for b in related[:5]:st.write(when(b['published'])+' · '+b['title'])
    peers=[error(b) for b in rows if not b['replay'] and b['kind']==c['kind'] and b['segment']==c['segment']
           and error(b) is not None and end(stamp(b['start']))+30*MIN<stamp(c['published'])]
    st.caption('Tidigare slutfel för samma segment och nyhetstyp · '+
               (f'{mean(peers):.2f} procentenheter i {len(peers)} fall' if len(peers)>=5 else f'{len(peers)} fall, minst 5 behövs'))
    with st.expander('Poäng, spärrar och språkversioner'):
        st.write('Ursprunglig grundpoäng '+str(c['base'])+' · 6.4 '+score(c['old']))
        for reason in c['why']:st.caption('6.4 · '+reason)
        for reason in c['diagnostics']:st.caption('6.8 · '+reason)
        for k,w in WEIGHTS.items():st.caption(f"{k} · {c['parts'][k]}/100 · vikt {w} %")
        st.caption('Historik · %d liknande, %d egna. Vid färre än tre används 45 som försiktig grundnivå.'%tuple(c['history']))
        for title in c['sources']:st.write(title)
    if route in SELECT:
        with st.expander('Skickat Telegram 6.8' if c.get('sent68') else 'Förhandsvisning 6.8'):
            st.text(c.get('telegram68') or preview(c))
    if safe_url(c.get('url')):st.link_button('Originalnyhet ↗',c['url'])

def compare(st,rows):
    st.subheader('6.4 och 6.8 på samma nyheter')
    back=st.checkbox('Visa efterberäkningar separat i stället för framåttest')
    sample=[c for c in rows if c['replay']==back]
    cost=st.number_input('Antagen total spread och avgifter i procentenheter',min_value=0.,value=.30,step=.05)
    st.caption('Efterberäkningar är inte skickade larm.' if back else 'Enbart beslut sparade vid den första skanningen.')
    complete=[c for c in sample if c.get('out')]
    st.write(f'{len(sample)} händelser · {len(complete)} med dagsutfall')
    metrics=[]
    for name,key in [('Tidigare motor','old'),('6.8 urval','new')]:
        def selected(c):return bool(c.get('sent') and not c.get('sent68')) if key=='old' else c['route'] in SELECT
        chosen=[c for c in sample if selected(c)]
        data=[c['out'][key] for c in complete if selected(c) and key in c['out']]
        net=[pct(d['close'],d['price'])-cost for d in data]
        col={'Urval':name,'Antal':len(chosen),'Mätbara':len(data)}
        for threshold in (2,5,10):
            wins=[c for c in complete if (move(c) or 0)>=threshold]
            col[f'Fångade ≥{threshold} %']=f'{sum(selected(c) for c in wins)}/{len(wins)}'
        col['Median netto till stängning']=fmt(median(net)) if net else '–'
        col['Median till topp netto']=fmt(median(pct(x['high'],x['price'])-cost for x in data)) if data else '–'
        col['Värsta nedgång']=fmt(min(pct(x['low'],x['price'])-cost for x in data)) if data else '–'
        metrics.append(col)
    st.dataframe(metrics,hide_index=True)
    st.caption('Täckning från öppning för förhandsnyheter, annars från före nyheten. Öppning måste vara observerad. Simulering från första handlade minut tidigast tre minuter efter beslut eller Telegram, tidigast öppning. Efterberäkning använder första upptäckt. Kostnaden är antagen. Toppen är ingen garanterad affär.')
    a=[c for c in complete if error(c) is not None]
    if a:
        st.write('Genomsnittligt absolut fel i procentenheter · '+str(len(a))+' första prognoser')
        st.write('Stängning %.2f · oförändrad kurs %.2f · topp %.2f'%(mean(error(c) for c in a),
            mean(abs(pct(c['out']['close'],c['ref'])) for c in a),
            mean(abs(pct(c['out']['high'],c['ref'])-c['first']['peak']) for c in a)))
    pairs=[]
    for c in a:
        m=c.get('later')
        if m:
            actual=pct(c['out']['close'],c['ref'])
            pairs.append((error(c),abs(actual-pct(m['price']*(1+m['close'][1]/100),c['ref']))))
    if pairs:
        st.write('Slutfel på samma %d fall · första %.2f → senaste %.2f pp'%(len(pairs),mean(x for x,y in pairs),mean(y for x,y in pairs)))
    days=sorted({c['start'][:10] for c in sample},reverse=True)
    st.dataframe([{'Dag':day,'Telegram':sum(bool(c.get('sent')) for c in sample if c['start'][:10]==day),
                    '6.8':sum(c['route'] in SELECT for c in sample if c['start'][:10]==day)} for day in days],hide_index=True)

def render(history=False):
    import streamlit as st
    st.subheader('Historik · hela urvalet' if history else 'Bevakning 6.8')
    st.caption('Telegram 6.8 aktivt · En notis per nyhet. Rörelsepoäng anger styrka, inte sannolikhet.')
    paths=books()
    if not paths:
        st.info('Väntar på första produktionskörningen för 6.8.')
        return
    rows=load(paths if history else paths[:2])
    if history:
        month=st.selectbox('Handelsmånad',['Alla månader']+[p.stem[-7:] for p in paths])
        a=[c for c in rows if month=='Alla månader' or c['start'].startswith(month)]
        mode=st.selectbox('Visa',['Missade uppgångar','Alla signaler','Träffsäkra prognoser','Felaktiga signaler','Alla analyser','Jämför 6.4 och 6.8'])
        if mode=='Jämför 6.4 och 6.8':return compare(st,a)
        threshold=st.selectbox('Minsta uppgång (%)',[2,5,10]) if mode=='Missade uppgångar' else 2
        st.caption({'Missade uppgångar':'Utan Telegram. Räknat från öppning för förhandsnyheter, annars från före nyheten.',
                    'Träffsäkra prognoser':'Framåttest med högst en procentenhets slutfel.',
                    'Felaktiga signaler':'Stängning under simulerad kurs tre minuter efter Telegram.'}.get(mode,''))
        a=[c for c in a if match(c,mode,threshold)]
    else:
        now=stamp(datetime.now(timezone.utc))
        a=[c for c in rows if now-stamp(c['published'])<=timedelta(days=7)]
        mode=st.radio('Visa',['Idag','Uppmätt ≥5 %','Trend','Senaste veckan'],horizontal=True)
        if mode=='Idag':a=[c for c in a if stamp(c['start']).date()==now.date() or stamp(c['published']).date()==now.date()]
        if mode=='Uppmätt ≥5 %':
            a=[c for c in a if c.get('observed_rise') and stamp(c['observed_rise']['quote']).date()==now.date()]
            st.caption('Dagens första sparade observation på minst +5 % per nyhet, även vid riskspärr. Flera nyheter kan avse samma rörelse.')
        elif mode=='Trend':a=[c for c in a if (c.get('trend') or c['route'] in SELECT or c.get('sent')) and sum(regular(stamp(c['start'])+timedelta(days=i)) for i in range((now.date()-stamp(c['start']).date()).days+1))<=3]
        elif not st.checkbox('Visa även bortsorterade'):
            a=[c for c in a if c['route']!='Övrig' or c.get('observed_rise')]
        if mode=='Uppmätt ≥5 %':a.sort(key=lambda c:c['observed_rise']['move'],reverse=True)
        else:a.sort(key=lambda c:(c['route'] in SELECT,bool(c.get('observed_rise')),c['move']),reverse=True)
    query=st.text_input('Sök bolag eller rubrik',key='history68' if history else 'live68').strip().casefold()
    a=[c for c in a if query in (c['company']+' '+' '.join(c['sources'])).casefold()]
    if not history and mode=='Trend':
        a.sort(key=lambda c:(c['published'],c['move']),reverse=True)
    if not a:
        st.info('Inga matchande kort. Dagsutfall hämtas efter kl. 18 när kursunderlag finns.')
        return
    st.caption(f'{len(a)} kort · {sum(c["route"] in SELECT for c in a)} valda av 6.8')
    if not history and not query:
        for x in a[:6]:
            st.caption(('🟠 ' if x['route']=='Explosiv' else '🟢 ' if x['route']=='Stark' else '◽ ')+
                       x['company']+' · '+str(x['move'])+' p · '+x['kind']+' · Risk '+x['risk']+(' · uppmätt '+fmt(x['observed_rise']['move']) if x.get('observed_rise') else ''))
    def label(j):
        c=a[j]
        return f"{c['company']} · {c['move']} p · {when(c['published'])} · {c['kind']}"
    j=st.selectbox('Välj nyhet',range(len(a)),format_func=label)
    card(st,a[j],rows)
