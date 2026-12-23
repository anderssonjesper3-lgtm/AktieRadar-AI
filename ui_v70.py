"""Read-only comparison of frozen and revised paths."""
from statistics import mean
import streamlit as st
from monitor_v70 import ROOT,FILE,PREFIX,read,stamp,minute,level,end,MIN,ret
from ui_v69 import money,clock,now_local,MINT,BLUE,GOLD,window,pct

def chart(card,series,s):
    import plotly.graph_objects as go
    fig=go.Figure()
    original=card['versions'][0]
    ref=card.get('ref')
    def label(t):return f'{9+t//60:02d}:{t%60:02d}'
    def trace(name,points,color,dash='solid',**kwargs):
        fig.add_scatter(name=name,x=[x for x,y in points],y=[y for x,y in points],
            customdata=[label(x) for x,y in points],mode='lines+markers',marker=dict(size=3),
            line=dict(width=2,dash=dash,color=color),hovertemplate='%{customdata} · %{y:.4f}<extra>%{fullData.name}</extra>',**kwargs)
    def path(v,i):
        base=v['base'] or ref
        return [(v['t'],base or 0)]+[(r[0],level(base,r[i]) if base else r[i]) for r in v['path']]
    trace('',path(s,1),'rgba(0,0,0,0)',showlegend=False)
    trace('',path(s,3),'rgba(0,0,0,0)',fill='tonexty',fillcolor='rgba(252,212,105,.14)',showlegend=False)
    if s!=original and (ref or bool(original['base'])==bool(s['base'])):trace('Första',path(original,2),'#C4B5FD','dot')
    trace('Prognos',path(s,2),GOLD,'dash')
    line=[(minute(stamp(t)),p) for t,p in series.get('line',[]) if ref or s['base']]
    before=[v for v in line if v[0]<=s['t']]
    after=[v for v in line if v[0]>s['t']]
    if before:trace('Kurs',before,MINT)
    if after:trace('Utfall',before[-1:]+after,BLUE)
    start=minute(stamp(card['start']))
    ticks=[start]+[x for x in range(90,510,90) if x-start>50 and 510-x>50]+[510]
    fig.update_layout(height=315,paper_bgcolor='#111F32',plot_bgcolor='#111F32',
        font=dict(color='#E3ECF6',size=11),margin=dict(l=4,r=4,t=14,b=0),separators=', ',
        legend=dict(orientation='h',y=-.15),xaxis=dict(tickvals=ticks,ticktext=list(map(label,ticks))),
        yaxis=dict(side='right',gridcolor='#2B3C52',nticks=5,ticksuffix='' if ref or s['base'] else ' %'))
    return fig

def comparison(book):
    rows=[]
    for c in book.values():
        versions=c['versions']
        results=c.get('results',{})
        for v in versions:
            x=results.get(v['recorded'])
            if x:
                rows.append(dict(Bolag=c['company'],Tid=clock(v['recorded']),Mönster=v['pattern'],
                    Prognos=round(v['close'],2),Utfall=round(x['actual'],2),
                    Fel=round(x['error'],2),Oförändrat=round(x['flat'],2),
                    **{'6.9':round(x['old'],2) if 'old' in x else None}))
    if rows:
        with st.expander('Dagens prognosfel · alla sparade versioner'):
            st.dataframe(rows,hide_index=True)
            st.caption('Prognos och utfall i procent från respektive startkurs. Absoluta fel i procentenheter. Flera mätningar per nyhet är beroende av varandra.')

def render():
    now=now_local()
    st.subheader('Dagsprognos 7.0')
    st.caption('Testas parallellt med 6.9 · påverkar inga Telegrambeslut')
    paths=sorted(ROOT.glob(FILE+'????-??-??.json'),reverse=True)
    if not paths:
        st.info('Väntar på första prognosen med tillräcklig historik.');return
    day=st.selectbox('Handelsdag',[x.stem[-10:] for x in paths],key='pattern70_day')
    book=read(ROOT/('pattern70_'+day+'.json'))
    data=read(ROOT/(PREFIX+day+'.json'))
    keys=sorted(book,key=lambda k:(book[k]['restricted'],book[k]['company'],k))
    st.caption(f"{len(keys)} nyheter · {sum(len(c['versions']) for c in book.values())} sparade prognoser")
    key=st.selectbox('Nyhet',keys,format_func=lambda k:book[k]['company']+' · '+clock(book[k]['published'])+' · '+book[k]['kind'],key='event70'+day)
    from shadow_ui_v68 import chart_data,quote_note,PREFIX as MONTH
    source=read(ROOT/(MONTH+day[:7]+'.json')).get(key,{})
    card=chart_data(dict(source,**book[key]),data.get(key,{}))
    series=card
    st.subheader(card['company'])
    st.write(card['title'])
    st.caption(f"Publicerad {stamp(card['published']):%d/%m %H:%M} · Nyhetspoäng {card['news']} · {card['kind']}")
    versions=card['versions'];first=versions[0]
    st.caption('Första beräkningen gjordes '+str(first.get('delay',0))+' min efter publicering.')
    if first.get('late'):
        st.caption('Sen start kl. '+clock(first['recorded'])+'. Första kurvan är en rekonstruktion baserad på nyheten. Tidigare rörelser ingår inte i utvärderingen.')
    choices=['Senaste']+[s['recorded'] for s in reversed(versions)]
    tag=lambda x:'Senaste' if x=='Senaste' else clock(x)+' · '+next(s['pattern'] for s in versions if s['recorded']==x)
    selected=st.selectbox('Prognosversion',choices,format_func=tag,key='version70'+key)
    s=versions[-1] if selected=='Senaste' else next(v for v in versions if v['recorded']==selected)
    ref=s.get('base') or card.get('ref')
    old=now>=end(stamp(card['start'])) or s!=versions[-1]
    stale=bool(s['quote'] and now-stamp(s['quote'])>20*MIN)
    st.markdown('**'+s['pattern']+'**')
    st.caption('Beräknad '+clock(s['recorded'])+(' · kurs kl. '+clock(s['quote']) if s['quote'] else ' · baserad på nyheten')+' · bas '+money(ref))
    if old:st.info('Historisk prognos')
    elif stale:st.warning('Kursen är äldre än 20 minuter. Inväntar färsk handel.')
    elif not s['quote']:st.caption('Inväntar färska kurser för en uppdaterad prognos.')
    if card['restricted']:st.warning('Riskspärr · endast scenario')
    def value(r):return money(level(ref,r)) if ref else pct(r)
    cols=st.columns(3)
    for col,name,k in zip(cols,['Botten','Stängning','Topp'],['bottom','close','peak']):
        col.metric(name,value(s[k]))
        if ref:col.caption(pct(s[k]))
    fig=chart(card,series,s)
    quote_note(fig,dict(card,ref=ref),minute)
    st.plotly_chart(fig,config={'displayModeBar':False,'scrollZoom':False},key='chart70'+key)
    st.caption('Gul streckad linje visar vald prognos. Lila visar första prognosen vid jämförelse. Skuggning visar de mittersta 50 % av jämförelserna. Blått visar senare avslut.')
    if s!=first and card.get('ref'):
        initial=level(card['ref'],first['close'])
        st.write('Stängningsprognos från **'+money(initial)+'** till **'+value(s['close'])+'**')
    if 'deviation' in s:st.caption('Avvikelse från prognos gjord '+clock(s['compared'])+' · '+pct(s['deviation']))
    if s.get('zones') and not stale and not old and not card['restricted']:
        st.write('Simulerad köpzon **'+window(s['zones'][:2])+'** · säljzon **'+window(s['zones'][2:])+'**')
        st.caption('Testnivåer med antagen kostnad 0,30 %. Kontrollera aktuell kurs och spread.')
    elif not old:st.caption('Inga aktuella testzoner med tillräckligt underlag och marginal.')
    if s['n']<10:st.warning('Få historiska fall. Stor osäkerhet.')
    st.write(f"**{s['n']} jämförelser** · {s['same']} samma bolag · {s['kind']} samma nyhetstyp · {s['shapes']} med jämförbar kurvform")
    st.caption(f"{s['wave']} av {s['n']} nådde +2 % från jämförelsepunkten före stängning. Frekvensen är historisk.")
    for label,k in [('Topp','peak_min'),('Botten','bottom_min')]:
        if s[k] is not None:st.caption(f"{label} · historisk mediantid {s[k]} min från prognosens kurspunkt")
    with st.expander('Hur vägs mönstret in?'):
        st.write('Kurvform, rekyl, nyhetspoäng, bolag och tid på dagen vägs ihop. Mönstret visar marknadens beteende. Det identifierar ingen enskild algoritm.')
        st.write('Volym mot tidigare dagar '+('%.2f×'%s['vol'] if s['vol'] else 'saknas')+' · OMXS30 senaste 15 min '+(pct(s['index']) if s['index'] is not None else 'saknas'))
        other='6.9' if s['old'] is not None else 'oförändrad kurs'
        st.caption(f"Ny modell {s['weight']:.0%} · {other} {1-s['weight']:.0%} · {s['trained']} tidigare bolagsdagar för viktning av mönstret.")
    if card.get('closed'):
        st.write('Sista observerade kurs **'+money(card['closed'])+'**')
        x=card['results'].get(s['recorded'])
        if x:
            st.write('Utfall '+pct(x['actual'])+' · faktisk topp '+pct(x['high'])+' · botten '+pct(x['low']))
            st.caption('Absolut stängningsfel i procentenheter · 7.0 %.2f · oförändrat %.2f'%(x['error'],x['flat'])+(' · 6.9 %.2f'%x['old'] if 'old' in x else ''))
            if 'curve' in x:st.caption('Genomsnittligt kurvfel %.2f procentenheter'%x['curve'])
        else:st.caption('För kort återstående handel för utvärdering.')
    comparison(book)
