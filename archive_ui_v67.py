"""Read-only history. Nothing here requests live prices or recomputes forecasts."""
from html import escape
from pathlib import Path
import json
from statistics import mean
from archive_v67 import PREFIX, stamp, end, MIN, checkpoint, regular
from news_presentation import price, pct, number

GOLD, BLUE, MINT = '#FBD46E', '#B4A0FF', '#56E5CC'

def clock(t):
    return stamp(t).strftime('%H:%M')

def money(p):
    return price(round(p,4)) if number(p) else '–'

def levels(model, base):
    if not model or not base:
        return None
    return [base*(1+r/100) for r in (model['close'][1],model['peak'],model['down'])]

def points(c):
    stop=end(stamp(c['start']))
    return [(stop+i*MIN,p,h,l) for i,p,h,l in c.get('series',[])]

def comparison(c):
    first=levels(c['first'] or c.get('replay'),c.get('ref'))
    mid=c.get('mid') or {}
    updated=levels(mid,mid.get('price'))
    bars=points(c)
    if updated:
        # Project the whole day using what was already observed plus the remaining horizon.
        prior=[b for b in bars if b[0]<=stamp(mid['at'])]
        if prior:
            updated[1]=max(updated[1],max(b[2] for b in prior))
            updated[2]=min(updated[2],min(b[3] for b in prior))
        elif not bars:
            updated[1:]=[None,None]
    actual=None
    if c.get('complete') and bars:
        actual=[bars[-1][1],max(b[2] for b in bars),min(b[3] for b in bars)]
    return first,updated,actual

def errors(c):
    a,b,y=comparison(c)
    if not y or not c.get('ref'):
        return None,None
    return tuple(abs(x[0]-y[0])*100/c['ref'] if x else None for x in
                 (a if c['first'] else None,b))

def chart(c):
    import plotly.graph_objects as go
    fig=go.Figure()
    def trace(name,color,xy,dash):
        fig.add_scatter(name=name,x=[t.strftime('%Y-%m-%d %H:%M:%S') for t,p in xy],
                        y=[p for t,p in xy],mode='lines+markers' if len(xy)<15 else 'lines',
                        marker=dict(size=5),line=dict(color=color,width=2.4,dash=dash),
                        hovertemplate='%{x|%H:%M} · %{y:.4f} kr<extra>%{fullData.name}</extra>')
    for m,label,color,at,p in (
        (c['first'] or c.get('replay'),'Notis' if c['first'] else 'Efterberäkning',GOLD,c['start'],c.get('ref')),
        (c.get('mid'),'Uppföljning',BLUE,(c.get('mid') or {}).get('at'),(c.get('mid') or {}).get('price'))):
        if not m or not m.get('path') or not p or m.get('n',0)<3:
            continue
        xy=[(stamp(at),p)]+[(stamp(u),p*(1+v[1]/100)) for u,v in m['path']]
        trace(label,color,xy,'dash' if color==GOLD else 'dot')
    bars=points(c)
    if bars:
        trace('Utfall' if c.get('complete') else 'Deldata',MINT,[(t,p) for t,p,h,l in bars],'solid')
    fig.update_layout(height=280,margin=dict(l=3,r=5,t=10,b=0),hovermode='x unified',
        paper_bgcolor='#111F32',plot_bgcolor='#111F32',font=dict(color='#D6E4F3',size=11),
        legend=dict(orientation='h',x=0,y=-.16),xaxis=dict(type='date',tickformat='%H:%M',nticks=5,showgrid=False),
        yaxis=dict(side='right',gridcolor='#2B3C52',nticks=5),separators=', ')
    return fig

def table(c):
    ref=c.get('ref')
    first,mid,actual=comparison(c)
    follow=c.get('mid') or {}
    label='Notis' if c['first'] or not c.get('replay') else 'Efteråt*'
    def cell(vals,i):
        if not vals or vals[i] is None:
            return '–'
        p=vals[i]
        return money(p)+('<br><small>'+pct(100*(p/ref-1))+'</small>' if ref else '')
    def err(v):
        return ('%.2f'%v).replace('.',',')+' pp' if v is not None else '–'
    def line(name,*values):
        return '<tr><th>'+name+'</th>'+''.join('<td>'+s+'</td>' for s in values)+'</tr>'
    out='<table class="hist67">'+line('Kurs',label,clock(follow['at']) if follow else 'Senare','Utfall')
    for i,name in enumerate(('Stängning','Högsta','Lägsta')):
        out+=line(name,*(cell(x,i) for x in (first,mid,actual)))
    e1,e2=errors(c)
    out+=line('Slutfel',err(e1),err(e2),'')
    if actual and ref:
        for i,name in ((1,'Toppfel'),(2,'Bottenfel')):
            def deviation(vals):
                return err(abs(vals[i]-actual[i])*100/ref) if vals and vals[i] is not None else '–'
            out+=line(name,deviation(first) if c['first'] else '–',deviation(mid),'')
    return out+'</table>'

def render_card(c):
    import streamlit as st
    from signal_panel_v51 import tile, safe_url
    from zone_ui_v63 import details
    v=c['view']
    radar=v.get('radar64') or {}
    def score(p):
        return f'{p:g}/100' if number(p) else '–'
    risk=(v.get('risk_v49') or {}).get('level','–')
    title=escape(str(c['title'] or v.get('title','')))
    company=escape(str(c['company']))
    date=stamp(c['published']).strftime('%d %b %Y · %H:%M')
    header=(f'<article class="radar-card" style="--accent:{MINT}"><div class="radar-head">'
            f'<strong>{date}</strong><span>Telegram {clock(c["sent"])}</span></div>'
            f'<div class="radar-company">{company}</div><div class="radar-title">{title}</div>'
            '<div class="radar-grid">'+tile('Poäng',score(radar.get('score',v.get('score'))),MINT)
            +tile('Entré',score(radar.get('entry')),GOLD)+tile('Explosivitet',score(radar.get('burst')),BLUE)
            +tile('Grundpoäng',score(v.get('score')),'#F1F5F9')+'</div></article>')
    st.markdown(header,unsafe_allow_html=True)
    st.caption(' · '.join(str(x) for x in (v.get('side'),radar.get('route'),v.get('kind'),'Risk '+str(risk)) if x))
    if c.get('replay') and not c['first']:
        st.warning('Efterberäkning* · Originalprognos saknas. Den gula kurvan är en rekonstruktion och räknas inte i träffsäkerheten.')
    elif c['first'] and not c['first'].get('path'):
        st.caption('Notisens prognosvärden finns sparade. Kurvan saknas för den här äldre notisen.')
    elif not c['first']:
        st.caption('Ingen sparad dagsprognos vid notisen.')
    fig=chart(c)
    if fig.data:
        st.plotly_chart(fig,use_container_width=True,config={'displayModeBar':False,'scrollZoom':False})
        st.caption('Kurvorna visar prognosernas median och observerade minutavslut i kronor. Linjerna förbinder mätpunkterna.')
    st.markdown(table(c),unsafe_allow_html=True)
    st.caption('Alla procenttal utgår från samma kurs före nyheten, '+money(c.get('ref'))+
               '. Felen är absoluta avvikelser i procentenheter. Poäng är modellens bedömningar vid notisen.')
    bars=points(c)
    if bars:
        st.caption('Högsta under minuten som slutade '+clock(max(bars,key=lambda b:b[2])[0])+
                   ' · Lägsta till '+clock(min(bars,key=lambda b:b[3])[0])+
                   ' · Sista minutavslut '+clock(bars[-1][0])+' (används som stängning).')
    if not c.get('complete'):
        if not c['exact'] or not regular(stamp(c['start'])) or not c['ticker']:
            st.info('Exakt nyhetstid, symbol eller ordinarie heldag saknas.')
        elif stamp_now()<end(stamp(c['start']))+30*MIN:
            st.info('Utfallet hämtas tidigast 18.00 svensk tid på handelsdagen.')
        else:
            st.info('Ofullständiga minutkurser eller saknad referenskurs. Inget slutfel beräknas.')
    mid=c.get('mid')
    if mid:
        st.caption('Uppföljning sparad '+clock(mid['recorded'])+' med kurs '+money(mid['price'])+' kl. '+clock(mid['at'])+
                   '. Högsta och lägsta inkluderar redan observerade nivåer fram till den kursen.')
    else:
        target=checkpoint(c)
        st.caption('Ingen sparad uppföljning.'+(' Planerad från '+clock(target)+'.' if target and v.get('radar64') else ''))
    with st.expander('Prognosunderlag och osäkerhet'):
        for name,m in [('Vid notis',c['first']),('Efterberäkning',c.get('replay')),('Uppföljning',mid)]:
            if not m:continue
            st.write(name+' · '+str(m['n'])+' jämförelser · '+str(m.get('near',0))+' liknande')
            st.caption('Mitten 50 % vid stängning '+pct(m['close'][0])+' till '+pct(m['close'][2])+
                       (' från uppföljningskursen' if name=='Uppföljning' else ' från referensen'))
            if m.get('broad'):st.caption('Bred historik · stor osäkerhet')
            if m['n']<3:st.caption('Färre än tre fall. Kurvan visas inte.')
        st.caption('Modellens topp och nedgång mäts från startnivån. Utfallet använder bästa och lägsta minutnotering efter nyheten. Kurser kan vara fördröjda och glesa.')
    with st.expander('Nyhetsanalys och Telegram'):
        for fact in v.get('facts',[]):st.write(fact)
        for k in ('impact','risk','novelty'):
            if v.get(k):st.write(v[k])
        for name,value in v.get('financial_rows',[]):st.text(str(name)+' · '+str(value))
        details(dict(sends=[(stamp(c['sent']),dict(view=v))],entry=dict(alert_minutes=c.get('minutes'))))
        url=safe_url(v.get('url'))
        if url:st.link_button('Originalnyhet ↗',url)
        for alert in c['alerts']:
            st.caption(clock(alert['sent'])+' · '+str(alert.get('mode') or 'Telegram'))
            st.text(alert.get('text') or 'Text saknas')
    with st.expander('Alla sparade värden vid notisen'):
        st.json(v,expanded=False)

def stamp_now():
    from datetime import datetime, timezone
    return stamp(datetime.now(timezone.utc))

def render():
    import streamlit as st
    st.subheader('Historikkort')
    st.caption('Från nyhet till stängning · svenska tider')
    st.markdown("""<style>
    table.hist67{width:100%;background:#111F32;color:#EDF4FF;border-radius:12px;overflow:hidden;border-collapse:collapse}
    table.hist67 td,table.hist67 th{padding:9px 3px;text-align:right;font-size:clamp(11px,3.2vw,15px);border:0;border-bottom:1px solid #293950;font-variant-numeric:tabular-nums}
    table.hist67 th{text-align:left;padding-left:7px}table.hist67 td:nth-child(2){color:#FBD46E}
    table.hist67 td:nth-child(3){color:#B4A0FF}table.hist67 td:last-child{color:#56E5CC;padding-right:7px}
    table.hist67 tr:first-child{background:#1A2D45;font-weight:700}table.hist67 small{font-size:.92em;opacity:.88}
    </style>""",unsafe_allow_html=True)
    files=sorted(Path(__file__).parent.glob(PREFIX+'????-??.json'),reverse=True)
    if not files:
        st.info('Biblioteket fylls vid nästa nyhetskörning.')
        return
    month=st.selectbox('Handelsmånad',files,format_func=lambda p:p.stem[-7:])
    cards=sorted(json.loads(month.read_text(encoding='utf8')).values(),key=lambda c:c['sent'],reverse=True)
    query=st.text_input('Sök bolag eller rubrik',placeholder='Till exempel White Pearl').strip().casefold()
    cards=[c for c in cards if query in (str(c['company'])+' '+str(c['title'])).casefold()]
    if st.checkbox('Endast kort med sparad originalprognos och utfall'):
        cards=[c for c in cards if errors(c)[0] is not None]
    if not cards:
        st.info('Inga matchande kort.')
        return
    scores=[errors(c) for c in cards if errors(c)[0] is not None]
    pairs=[s for s in scores if s[1] is not None]
    st.caption(f'{len(cards)} kort · {len(scores)} utvärderade originalprognoser')
    if scores:
        st.write(('Genomsnittligt slutfel vid notis %.2f pp'%mean(s[0] for s in scores)).replace('.',','))
    if pairs:
        st.caption(('Samma %d kort · slutfel %.2f pp vid notis → %.2f pp vid uppföljning'%(
            len(pairs),mean(s[0] for s in pairs),mean(s[1] for s in pairs))).replace('.',','))
    def label(i):
        c=cards[i]
        return stamp(c['sent']).strftime('%d/%m %H:%M:%S')+' · '+str(c['company'])+' · '+str(c['title'])[:55]
    i=st.selectbox('Välj nyhetskort',range(len(cards)),format_func=label)
    render_card(cards[i])
