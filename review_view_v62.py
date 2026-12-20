import streamlit as st
from entry_view_v61 import ledger
from forecast_v59 import stamp
from news_presentation import pct,price

def render():
    st.header('6.2 · Nyheter som valdes bort')
    st.caption('Separat test från radarns första upptäckt. Telegramportföljen räknar från utskicket.')
    report,source=ledger()
    rows=sorted(report.get('review62',{}).values(),key=lambda x:x['sent'],reverse=True)
    st.caption(source+' · positiva nyheter med sparad första analys · uppdateras efter stängning')
    if not rows:
        st.info('Väntar på nya nyheter med 6.2-analys. Äldre poäng återskapas inte.')
        return
    wait=str(st.radio('Minuter efter upptäckt',[1,2,3],horizontal=True))
    groups=['Telegram','Parallelltest','Bortfiltrerad']
    summary=[]
    for group in groups:
        subset=[x for x in rows if x['group']==group]
        fills=[x['fills'][wait] for x in subset if wait in x['fills']]
        n=len(fills)
        summary.append({'Grupp':group,'Nyheter':len(subset),'Mätta':n,
            'Positivt slut':f"{sum(f['ret']>0 for f in fills)/n:.0%}" if n else '–',
            'Snitt':pct(sum(f['ret'] for f in fills)/n) if n else '–',
            'Nådde +2 %':str(sum(f['high']>=2 for f in fills)) if n else '–'})
    st.dataframe(summary,hide_index=True)
    st.caption('Parallelltest visar extra kandidater utan Telegram. Simulerat köp vid första handlade hela minut efter väntetiden. Sista handlade minut nära stängning används som slutkurs. Utan spread och avgifter. Saknade utfall utesluts.')
    selection=st.selectbox('Visa grupp',['Alla utan Telegram',*groups])
    for x in rows:
        if selection=='Alla utan Telegram' and x['group']=='Telegram':continue
        if selection!='Alla utan Telegram' and selection!=x['group']:continue
        fill=x['fills'].get(wait)
        outcome=pct(fill['ret']) if fill else x['status']
        with st.expander(x['company']+' · '+stamp(x['sent']).strftime('%d/%m %H:%M')+' · '+outcome):
            st.write(f"{x['group']} · Nyhet {x['score']} · Explosionspotential {x['burst']} · Entré {x['entry'] if x['entry'] is not None else '–'}")
            if x['routes']:st.write('Regler som matchade · '+' · '.join(x['routes']))
            if x['reasons']:st.caption('Filter · '+' · '.join(x['reasons']))
            if fill:
                st.write(f"{stamp(fill['at']):%H:%M} · {price(fill['price'])} → {price(fill['exit'])}")
                st.write(f"Högst {pct(fill['high'])} · Lägst {pct(fill['low'])} · Slut {pct(fill['ret'])}")
