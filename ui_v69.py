"""Intraday view. Manual prices remain private to the Streamlit session."""
from datetime import datetime,timezone
from html import escape
from statistics import mean
import streamlit as st
from monitor_v69 import ROOT,PREFIX,read,minute,window
from intraday_v69 import evaluate,BUY,SELL,WATCH,WAIT,MAX_AGE,MODELS,COST,stamp,end,MIN,ret,level
from news_presentation import price,pct

MINT='#5EEAD4'
GOLD='#FCD469'
BLUE='#93C5FD'

def now_local():
    return stamp(datetime.now(timezone.utc))

def clock(t):
    return stamp(t).strftime('%H:%M')

def money(p):
    return price(round(p,4)) if p else '–'

def current(card,now):
    snaps=card['snapshots']
    if not snaps:return WAIT
    r=snaps[-1]
    if not 0<=(now-stamp(r['at']))/MIN<=MAX_AGE or now>=end(stamp(r['at']))-15*MIN:return WAIT
    return r['decision']['status']

def summary():
    now=now_local()
    cards=read(ROOT/(PREFIX+str(now.date())+'.json'))
    if not cards:return
    active=[(c,current(c,now)) for c in cards.values()]
    alerts=[c['meta']['company']+' · '+s for c,s in active if s in (BUY,SELL)]
    st.caption('Intradag 6.9 · '+str(len(cards))+' nyheter · '+(' / '.join(alerts[:4]) if alerts else 'Inga aktuella köp- eller säljlägen'))

def graph(card,r,d):
    import plotly.graph_objects as go
    fig=go.Figure()
    def trace(name,xy,color,dash='solid',**kwargs):
        fig.add_scatter(name=name,x=[x for x,y in xy],y=[y for x,y in xy],
            mode='lines+markers' if len(xy)<15 else 'lines',marker=dict(size=4),
            line=dict(color=color,dash=dash,width=2.3),**kwargs)
    m=r['model'];at=minute(stamp(r['at']));p=r['p']
    label=lambda x:f'{9+int(x)//60:02d}:{int(x)%60:02d}'
    seen=[(minute(stamp(t)),v) for t,v in card['line'] if stamp(t)<=stamp(r['at'])]
    later=[(minute(stamp(t)),v) for t,v in card['line'] if stamp(t)>stamp(r['at'])]
    if seen:trace('Observerat',seen,MINT)
    if m:
        path=[(at,0,0,0)]+m['path']
        for k in (1,3):
            trace('',[(a[0],level(p,a[k])) for a in path],'rgba(0,0,0,0)',showlegend=False,
                  fill='tonexty' if k==3 else None,fillcolor='rgba(252,212,105,.13)',hoverinfo='skip')
        trace('Prognos',[(a[0],level(p,a[2])) for a in path],GOLD,'dash')
        if d['score'] is not None:
            for lo,hi,c in [(r['buy'][0],d['ceiling'],MINT),(*d.get('exit_zone',r['sell']),BLUE)]:
                if lo<hi:fig.add_shape(type='rect',x0=at,x1=510,y0=lo,y1=hi,fillcolor=c,opacity=.19,line_width=0,layer='below')
    if later:trace('Senare utfall',[(at,p)]+later,BLUE)
    start=seen[0][0] if seen else at
    ticks=sorted(set([start,510]+[i for i in range(0,510,90) if i-start>45 and 510-i>45]))
    fig.update_traces(customdata=None)
    for tr in fig.data:
        if tr.name:
            tr.customdata=[label(x) for x in tr.x]
            tr.hovertemplate='%{customdata} · %{y:.4f} kr<extra>%{fullData.name}</extra>'
    fig.update_layout(height=282,paper_bgcolor='#111F32',plot_bgcolor='#111F32',
        font=dict(color='#E3ECF6',size=11),margin=dict(l=5,r=6,t=12,b=0),separators=', ',
        legend=dict(orientation='h',y=-.14),xaxis=dict(tickvals=ticks,ticktext=list(map(label,ticks)),showgrid=False),
        yaxis=dict(side='right',gridcolor='#2B3C52',nticks=5))
    return fig

def manual(card,r,now):
    k='69'+card['meta']['published']+card['meta']['company']+card['meta']['title'][:45]
    with st.expander('Avanza · egen kurs och innehav'):
        st.caption('Ange priser i kronor. Noll lämnar fältet tomt. Dina uppgifter används bara i den här sessionen.')
        with st.form(k):
            l,h=st.columns(2)
            bid=l.number_input('Köp (bud)',min_value=0.,step=.01,format='%.4f',key=k+'b')
            ask=h.number_input('Sälj (utbud)',min_value=0.,step=.01,format='%.4f',key=k+'a')
            holding=st.number_input('Min inköpskurs',min_value=0.,step=.01,format='%.4f',key=k+'p')
            fee=st.number_input('Antagen total kostnad i %',min_value=0.,max_value=10.,value=COST,step=.05,key=k+'f')
            if st.form_submit_button('Räkna om läget'):
                st.session_state[k+'values']=(now,bid,ask,holding,fee)
        st.caption('Utan orderdjup används antagen totalkostnad. Med båda kurserna läggs angiven avgift ovanpå spreaden. Manuell kurs gäller i tre minuter och ändrar inte marknadsprognosen.')
        def reset():
            for field in ('values','a','b','f','p'):st.session_state.pop(k+field,None)
        st.button('Rensa egna värden',key=k+'clear',on_click=reset)
    values=st.session_state.get(k+'values')
    if not values:return None
    t,bid,ask,holding,fee=values
    if now-t>=3*MIN:
        st.caption('Egen kurs har löpt ut. Visar radarns kurs.')
        return None
    previous=next((s for s in card['snapshots'] if s['at']==card['alerts'].get(BUY,{}).get('quote')),None)
    try:
        result=evaluate(r,now,bid or None,ask or None,fee,holding or None,previous)
    except ValueError as exc:
        st.warning(str(exc));return None
    st.caption('Egen jämförelse '+clock(t)+' · köp från '+money(ask or r['p'])+' · sälj till '+money(bid or r['p']))
    if 'pnl' in result:st.write('Från inköpskurs efter angiven avgift **'+pct(result['pnl'])+'**')
    return result

def render_card(card,now):
    from signal_panel_v51 import tile,safe_url
    c=card['meta'];snaps=card['snapshots']
    st.subheader(c['company'])
    st.write(c['title'])
    st.caption(f"{c['kind']} · {clock(c['published'])} · Nyhet {c['news']} · Rörelse {c['move']} · Risk {c['risk']}")
    if not snaps:
        st.info('Väntar på första kurs efter nyheten.');return
    idx=len(snaps)-1
    if len(snaps)>1:
        labels=[x['at'] for x in reversed(snaps)]
        choice=st.selectbox('Sparad bedömning',labels,format_func=lambda t:clock(t)+' · '+next(x['decision']['status'] for x in snaps if x['at']==t))
        idx=next(i for i,x in enumerate(snaps) if x['at']==choice)
    r=snaps[idx];m=r['model'];f=r['f'];d=r['decision'];t=stamp(r['at'])
    historical=idx<len(snaps)-1 or now>=end(t)
    st.caption('Minutavslut '+clock(t)+' · bedömning '+clock(r['recorded'])+' · '+money(r['p']))
    if historical:
        st.info('Historisk bedömning. Senare kursutfall visas i blått.')
    else:
        auto=evaluate(r,now) if (now-t)/MIN>MAX_AGE or now>=end(t)-15*MIN else d
        d=manual(card,r,now) or auto
        st.caption(f"Kursen är {max(0,int((now-t)/MIN))} minuter gammal. Kontrollera aktuellt pris i Avanza.")
    accent={BUY:MINT,SELL:BLUE,WATCH:GOLD}.get(d['status'],'#FFA6A6')
    score=str(d['score'])+'/100' if d.get('score') is not None else '–'
    html=f'<article class="radar-card" style="--accent:{accent}"><div class="radar-head"><strong>{escape(d["status"])}</strong><span>Entré {score}</span></div>'
    html+='<div class="radar-title">'+escape(f['pattern']+' · '+d['reason'])+'</div>'
    if m:
        html+='<div class="radar-grid">'+tile('Möjlig topp',money(r['target']),MINT)+tile('Möjlig botten',money(r['floor']),'#FCA5A5')+tile('Stängning',money(r['expected']),GOLD)+tile('Till topp netto',pct(d['top']),BLUE)+'</div>'
    st.markdown(html+'</article>',unsafe_allow_html=True)
    if r['restricted']:st.warning('Endast scenario. Risk eller nyhetsunderlag spärrar entré. '+ ' · '.join(c['warnings'] or []))
    if m:
        if d['score'] is not None:
            if r['buy'][0]<=d['ceiling']:
                st.write('🟢 **Bevakad köpzon**  '+window([r['buy'][0],d['ceiling']]))
            else:st.caption('Inget köpintervall med tillräcklig marginal.')
            if d.get('exit_zone') or r['sell'][1]>r['sell'][0]:st.write('🔵 **Målområde för sälj**  '+window(d.get('exit_zone',r['sell'])))
        st.caption('Till stängning '+pct(d['close'])+' · till nedsida '+pct(d['down'])+
                   ' · antagen kostnad '+str(round(d['cost'],2)).replace('.',',')+' %. Zoner är modellnivåer, inga order.')
    st.plotly_chart(graph(card,r,d),config={'displayModeBar':False,'scrollZoom':False})
    if m:
        st.caption('Gul linje visar prognosen. Skuggning visar spridningen mellan jämförelser. Rektanglar anger bevakade priszoner.')
        quality='Begränsat' if not m['adequate'] else 'Jämförbart' if m['edge'] else 'Ingen visad fördel'
        st.write(f"**{quality} underlag** · {m['n']} närmaste av {m['total']} fall")
        for label,key in [('Till topp','to_high'),('Till botten','to_low')]:
            if m[key] is not None:st.caption(label+' · historisk median '+str(round(m[key]))+' min från kursens tidpunkt')
        with st.expander('Mål, nedsida och prognosfel'):
            n=m['n']
            st.write(f"Av {n} fall nådde {m['up']} minst +2 %, {m['big']} minst +5 % och {m['down']} minst 2 % ned. {m['wins']} slutade högre.")
            st.dataframe([{'Nivåer':f'+{up} / −{stop} %','Upp först':f'{100*x/n:.0f} %','Ned först':f'{100*y/n:.0f} %','Ingen':n-x-y}
                          for up,stop in [(2,2),(3,2),(5,3)] for x,y,z in [m['first'][str(up)]]],hide_index=True)
            st.caption('Frekvenser bland tidigare minutavslut från samma tidshorisont. Rörelser mellan avslut kan saknas. Ingen garanti för avslut i orderboken.')
            st.dataframe([{'Modell':name,'Slut':pct(m['models'][i]),'Vikt':f"{100*m['weights'][i]:.0f} %",
                'Snittfel (pp)':round(m['mae'][i],2) if m['mae'] else None} for i,name in enumerate(MODELS)],hide_index=True)
            if m.get('combined') is not None:st.caption('Viktad prognos · snittfel %.2f procentenheter'%m['combined'])
            st.caption(f"{m['tests']} tidsordnade historiska jämförelser. Vid få fall används fasta vikter.")
    with st.expander('Trend, volym och signaler'):
        st.write(' · '.join(k+' min '+(pct(v) if v is not None else '–') for k,v in f['delta'].items()))
        st.write('Från topp '+pct(f['draw'])+' · från 15-minutersbotten '+pct(f['bounce']))
        st.caption('EMA 9 / 21 · '+money(f['fast']*r['basis']/100)+' / '+money(f['slow']*r['basis']/100)+
                   ' · VWAP '+money(r['tech']['vwap']))
        st.caption('Volym senaste 15 min mot samma tid tidigare dagar · '+('%.2f×'%r['tech']['volume'] if r['tech']['volume'] else 'underlag saknas'))
        for a in card['alerts'].values():st.text(a['text'])
        if safe_url(c.get('url')):st.link_button('Originalnyhet ↗',c['url'])
    if card.get('results'):
        st.markdown('**Utvärdering för vald tidpunkt**')
        x=card['results'].get(r['at'],{})
        st.write(x.get('status','Utfall saknas'))
        if x.get('touch'):st.caption('Entrézon berörd '+clock(x['touch']))
        if x.get('fill'):st.write('Simulerad entré '+clock(x['fill'])+' · '+money(x['price'])+' · till stängning netto '+pct(x['close_net'])+' · största nedgång till mål eller stängning '+pct(x['adverse']))
        if x.get('target_at'):st.write('Mål berört '+clock(x['target_at'])+' · hypotetiskt netto '+pct(x.get('target_net')))
        if 'error' in x:st.caption('Absolut fel vid stängning %.2f pp · oförändrat %.2f pp · toppfel %.2f pp'%(x['error'],x['flat'],x['peak_error']))
        st.caption('Tidigare än tre minuter efter bedömningen räknas inte. Simulering kräver nästa minutöppning i zonen inom fem minuter. 0,30 % kostnad. Målberöring är inte ett bekräftat avslut.')

def render():
    now=now_local()
    st.subheader('Intradag 6.9')
    st.caption('Ny bedömning vid nya kursdata · automatiska notiser vid ändrat läge · ingen orderläggning')
    paths=sorted(ROOT.glob(PREFIX+'????-??-??.json'),reverse=True)
    if not paths:
        st.info('Väntar på första intradagskörningen med kursdata.');return
    path=st.selectbox('Handelsdag',paths,format_func=lambda p:p.stem[-10:],key='intraday69_day')
    items=list(read(path).values())
    if not items:return
    if path.stem[-10:]!=str(now.date()):st.warning('Du visar en tidigare handelsdag.')
    items.sort(key=lambda c:(current(c,now) in (BUY,SELL),bool(c['alerts']),c['meta']['move']),reverse=True)
    st.caption(f"{len(items)} nyheter · {sum(len(c['alerts']) for c in items)} bekräftade lägesnotiser")
    def label(j):
        c=items[j]
        return c['meta']['company']+' · '+current(c,now)+' · '+clock(c['meta']['published'])+' · '+c['meta']['kind']
    j=st.selectbox('Välj nyhet',range(len(items)),format_func=label)
    render_card(items[j],now)
