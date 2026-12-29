"""Isolated portfolio page; private records live only in session and exported JSON."""
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from portfolio_core import (BOOKS,BENCH,new_state,validate,total,mark,trade,activate_index,deposit,distribution,snapshot,signal,combined_score)

LABELS={'actual':'Min portfölj','shadow':'Skuggportfölj','ai':'AI-testportfölj','index':'Globalt index'}
WATCH={'VWCE.DE':('Global aktiemarknad','EUR'),'OMXS30':('Sverige','SEK'),'CL=F':('Olja WTI','USD'),'HG=F':('Koppar','USD'),'GC=F':('Guld','USD'),'SMH':('Halvledare','USD'),'XLI':('Industri','USD'),'XLF':('Finans','USD'),'XLV':('Hälsovård','USD'),'XLE':('Energi','USD')}
def today(): return datetime.now(ZoneInfo('Europe/Stockholm')).date().isoformat()
def kr(v): return f'{v:,.0f} kr'.replace(',',' ')

@st.cache_data(ttl=1800,show_spinner=False)
def history(symbol,currency):
    import yfinance as yf
    if not symbol: return None
    h=yf.Ticker(symbol).history(period='1y',auto_adjust=False,timeout=10)
    if h.empty or 'Close' not in h: return None
    h.index=pd.to_datetime(h.index).tz_localize(None).normalize()
    closes=h['Close'].dropna()
    adjusted=h['Adj Close'].dropna() if 'Adj Close' in h else pd.Series(dtype=float)
    if currency in ('EUR','USD'):
        fx=yf.Ticker(currency+'SEK=X').history(period='1y',auto_adjust=False,timeout=10)['Close'].dropna()
        fx.index=pd.to_datetime(fx.index).tz_localize(None).normalize()
        if fx.empty: return None
        rate=fx.reindex(closes.index.union(fx.index)).sort_index().ffill().reindex(closes.index)
        closes=(closes*rate).dropna(); adjusted=(adjusted*rate).dropna()
    elif currency!='SEK': return None
    if closes.empty: return None
    return {'date':closes.index[-1].date().isoformat(),'price':float(closes.iloc[-1]),'adjusted':[(d.date().isoformat(),float(v)) for d,v in adjusted.items()], 'signal':signal(adjusted.tolist())}

@st.cache_data(ttl=3600,show_spinner=False)
def public_research(symbol):
    import yfinance as yf
    t=yf.Ticker(symbol)
    try: info=t.get_info()
    except Exception: info={}
    keys={'trailingPE':'P/E historiskt','forwardPE':'P/E framåtblickande','profitMargins':'Nettomarginal','revenueGrowth':'Omsättningstillväxt','debtToEquity':'Skuld/eget kapital','dividendYield':'Direktavkastning (källvärde)','expenseRatio':'Fondavgift (källvärde)'}
    facts={label:info[k] for k,label in keys.items() if isinstance(info.get(k),(float,int)) and pd.notna(info[k])}
    news=[]
    try:
        for x in t.get_news(count=8):
            c=x.get('content',x)
            link=(c.get('canonicalUrl') or {}).get('url') or c.get('link','')
            title=c.get('title','')
            if title: news.append({'title':title,'date':c.get('pubDate',''),'url':link if isinstance(link,str) and link.startswith(('https://','http://')) else ''})
    except Exception: pass
    return facts,news

def render():
    st.title('PortföljRadar AI 1.0')
    st.caption('5–10 år · medelhög risk · inga automatiska order')
    st.info('Privat sessionsjournal: ladda upp din JSON-fil och spara en ny kopia efter ändringar. Inga portföljbelopp skrivs till GitHub. Automatisk kursuppdatering är möjlig i denna öppna vy; offline och fondkurser kräver manuell inmatning.')
    upload=st.file_uploader('Öppna din privata portföljfil (.json)',type=['json'],key='pr_upload')
    if upload is not None and st.button('Läs in portfölj',key='pr_import'):
        try:
            if upload.size>5_000_000: raise ValueError('Filen är för stor')
            st.session_state.pr_state=validate(json.loads(upload.getvalue()))
            st.session_state.pr_market={}
        except Exception as e: st.error(f'Import stoppad: {e}')
    if 'pr_state' not in st.session_state:
        st.caption('Ingen portfölj laddad. Du kan också starta en tom privat journal.')
        if st.button('Starta tom journal',key='pr_empty'):
            st.session_state.pr_state=new_state([],0,today()); st.rerun()
        return
    s=st.session_state.pr_state
    market=st.session_state.setdefault('pr_market',{})
    def refresh():
        for k,m in s['assets'].items():
            if not m.get('symbol'): continue
            try:
                h=history(m['symbol'],m['currency'])
                if not h: raise ValueError('Ingen data')
                market[k]=h
                if k==BENCH:
                    series=dict(h['adjusted'])
                    if s['benchmark_pending'] and s['start'] in series: activate_index(s,series[s['start']],s['start'])
                    if not s['benchmark_pending'] and h['adjusted']:
                        d,p=h['adjusted'][-1]; mark(s,k,p,d,'Yahoo justerad SEK')
                elif m.get('unit')!='normaliserad fondandel':
                    mark(s,k,h['price'],h['date'],'Yahoo stängning SEK')
            except Exception:
                market[k]={'error':'Kurs saknas – tidigare värde behålls'}
        st.session_state.pr_market=market
        st.session_state.pr_updated=datetime.now(ZoneInfo('Europe/Stockholm')).isoformat(timespec='minutes')
    if st.button('Uppdatera kurser och trender',type='primary',key='pr_refresh'):
        with st.spinner('Hämtar offentliga kursserier (kan ta en stund)'): refresh()
    @st.fragment(run_every='30m')
    def live_status():
        now=datetime.now(ZoneInfo('Europe/Stockholm'))
        last=st.session_state.get('pr_updated')
        if last and (now-datetime.fromisoformat(last)).total_seconds()>=1800:
            with st.spinner('Uppdaterar kursdata'): refresh()
            st.rerun()
        st.caption('Senast försökt uppdatera: '+(last or 'inte ännu')+' · automatisk uppdatering efter första hämtning, medan appen är öppen')
    live_status()
    st.download_button('Spara privat portföljfil',json.dumps(s,ensure_ascii=False,indent=2,allow_nan=False),file_name='PortfoljRadar_portfolj.json',mime='application/json',key='pr_save')
    columns=st.columns(2)
    for i,b in enumerate(BOOKS):
        with columns[i%2]:
            if b=='index' and s['benchmark_pending']: st.metric(LABELS[b],'Ej aktiverat')
            else: st.metric(LABELS[b],kr(total(s,b)))
    st.caption('Värden kan ha olika kursdatum. Indexet är en ackumulerande global ETF-proxy i SEK. Skuggportföljen behåller startvikternas fördelning av nya insättningar; AI-boken fylls via godkända fiktiva affärer.')
    tabs=st.tabs(['Innehav & poäng','Kapital & logg','Omvärld & kandidater','Jämförelse'])
    with tabs[0]:
        rows=[]
        for k,m in s['assets'].items():
            if k==BENCH or k not in s['marks']: continue
            q=s['books']['actual']['positions'].get(k,0); p=s['marks'][k]
            quote=market.get(k,{})
            t=quote.get('signal')
            if not quote.get('date') or (date.fromisoformat(today())-date.fromisoformat(quote['date'])).days>7: t=None
            sc=combined_score(t,s['research'].get(k))
            rows.append({'Innehav':m['name'],'Grupp':m['group'],'Tema':m['theme'],'Värde SEK':round(q*p['price'],2),'Vikt %':round(100*q*p['price']/max(total(s,'actual'),.01),1),'Kursdatum':p['date'],'Källa':p['source'],'Trend 0–100':t['score'] if t else None,'Köpkvalitet 0–100':sc,'Status':market.get(k,{}).get('error','Analysunderlag saknas' if sc is None else 'Bedömningsunderlag – ej köporder')})
        if rows:
            df=pd.DataFrame(rows)
            st.dataframe(df.sort_values('Värde SEK',ascending=False),hide_index=True,use_container_width=True)
            st.subheader('Köppotential – endast fullständigt analysunderlag')
            ranked=df[df['Köpkvalitet 0–100'].notna()].sort_values('Köpkvalitet 0–100',ascending=False)
            if ranked.empty: st.info('Inga kompletta analyser ännu. Ingen omfördelning rekommenderas.')
            else: st.dataframe(ranked[['Innehav','Köpkvalitet 0–100','Vikt %','Kursdatum']],hide_index=True,use_container_width=True)
            st.caption('Inget automatiskt köp-/säljbeslut. Bedöm överlapp, kostnad och risk innan en eventuell kapitalfördelning.')
        if rows:
            st.subheader('Temavikter – grov klassificering')
            st.bar_chart(pd.DataFrame(rows).groupby('Tema')['Värde SEK'].sum())
            st.caption('Temavikter är inte genomlysta underliggande innehav; överlapp behöver verifieras i fondrapporter.')
            for theme,group in pd.DataFrame(rows).groupby('Tema'):
                if len(group)>1:
                    st.write(f'Möjligt temaöverlapp: {theme} – {", ".join(group["Innehav"].tolist())}')
            st.caption('Gemensamt tema innebär inte att underliggande aktier är identiska.')
        ids=[k for k in s['assets'] if k!=BENCH]
        if ids:
            selected=st.selectbox('Fördjupa innehav',ids,format_func=lambda k:s['assets'][k]['name'],key='pr_detail')
            h=market.get(selected,{}); t=h.get('signal')
            with st.expander('Ändra kurskälla'):
                with st.form('pr_symbol'):
                    symbol=st.text_input('Verifierad Yahoo-symbol',s['assets'][selected].get('symbol',''))
                    if st.form_submit_button('Spara symbol'):
                        s['assets'][selected]['symbol']=symbol.strip(); market.pop(selected,None); st.rerun()
            if h.get('adjusted'): st.line_chart(pd.DataFrame(h['adjusted'],columns=['Datum','Justerad SEK']).set_index('Datum'))
            if t:
                st.write(f"1 mån {t['r1']:+.1%} · 3 mån {t['r3']:+.1%} · 6 mån {t['r6']:+.1%} · volatilitet {t['vol']:.1%}")
            st.caption('Trendpoäng är historisk relativ riktning, inte framtida avkastning eller sannolikhet. Totalpoäng kräver även källbelagd manuell fundamental bedömning, max 90 dagar gammal.')
            symbol=s['assets'][selected].get('symbol')
            if symbol and st.button('Hämta nyheter och tillgängliga nyckeltal',key='pr_news'):
                try:
                    with st.spinner('Hämtar offentliga uppgifter'): st.session_state['pr_facts_'+selected]=public_research(symbol)
                except Exception: st.warning('Källan svarade inte')
            if 'pr_facts_'+selected in st.session_state:
                facts,news=st.session_state['pr_facts_'+selected]
                st.caption('Yahoo Finance · kontrollera mot bolagets rapporter. Källvärden kan saknas eller vara gamla.')
                if facts: st.json(facts,expanded=False)
                for item in news:
                    st.write(item['title'],item['date'])
                    if item['url']: st.link_button('Läs originalet',item['url'])
                if not facts and not news: st.info('Ingen tillgänglig data från källan')
            prev=s['research'].get(selected,{})
            with st.form('pr_research'):
                quality=st.slider('Finansiell kvalitet',0,100,int(prev.get('quality',50)))
                valuation=st.slider('Värdering',0,100,int(prev.get('valuation',50)))
                outlook=st.slider('Utsikter 3–12 mån',0,100,int(prev.get('outlook',50)))
                risk=st.slider('Riskkvalitet (högre = lägre bedömd risk)',0,100,int(prev.get('risk',50)))
                source=st.text_input('Källa (rapport / länk)',prev.get('source',''))
                note=st.text_area('Motivering och alternativa scenarier',prev.get('note',''))
                if st.form_submit_button('Spara analys'):
                    if not source.strip() or not note.strip(): st.error('Källa och motivering krävs')
                    else:
                        s['research'][selected]={'quality':quality,'valuation':valuation,'outlook':outlook,'risk':risk,'source':source,'note':note,'date':today()}; st.rerun()
    with tabs[1]:
        ids=[k for k in s['assets'] if k!=BENCH]
        with st.expander('Lägg till nytt instrument'):
            with st.form('pr_add'):
                name=st.text_input('Namn'); symbol=st.text_input('Yahoo-symbol (valfri, verifiera själv)')
                currency=st.selectbox('Handelsvaluta',['SEK','EUR','USD'])
                group=st.selectbox('Typ',['Aktie','Fond','ETF']); theme=st.text_input('Tema')
                unit=st.selectbox('Enhet',['andel','normaliserad fondandel'])
                price=st.number_input('Aktuell SEK-kurs per enhet',min_value=.000001,value=1.,format='%.6f')
                if st.form_submit_button('Lägg till instrument'):
                    import uuid
                    if not name.strip(): st.error('Namn krävs')
                    else:
                        k=uuid.uuid4().hex; s['assets'][k]={'name':name,'symbol':symbol.strip(),'currency':currency,'group':group,'theme':theme or 'Okänt','unit':unit,'note':''}; mark(s,k,price,today(),'Manuell kurs'); st.rerun()
        if ids:
            with st.form('pr_mark'):
                k=st.selectbox('Manuell kurs / fondvärde',ids,format_func=lambda k:s['assets'][k]['name'])
                p=st.number_input('SEK per enhet (för normaliserad fond: positionens värde / antal enheter)',min_value=.000001,value=1.,format='%.6f')
                day=st.date_input('Kursdatum')
                if st.form_submit_button('Spara kurs'):
                    if mark(s,k,p,day.isoformat(),'Manuell kurs'): st.rerun()
                    else: st.error('Äldre kurs ersätter inte en nyare kurs')
            with st.form('pr_trade'):
                book=st.selectbox('Portfölj',['actual','ai'],format_func=lambda b:LABELS[b])
                k=st.selectbox('Instrument',ids,format_func=lambda k:s['assets'][k]['name'])
                side=st.radio('Typ',['buy','sell'],format_func=lambda x:'Köp' if x=='buy' else 'Sälj',horizontal=True)
                q=st.number_input('Antal enheter',min_value=.000001,value=1.,format='%.6f')
                p=st.number_input('Affärskurs i SEK',min_value=.000001,value=1.,format='%.6f')
                fee=st.number_input('Courtage + övriga affärskostnader SEK',min_value=0.,value=0.)
                day=st.date_input('Affärsdatum'); reason=st.text_area('Motivering')
                if st.form_submit_button('Registrera affär'):
                    try: trade(s,book,k,side,q,p,fee,day.isoformat(),reason); st.rerun()
                    except ValueError as e: st.error(str(e))
            with st.form('pr_dist'):
                k=st.selectbox('Utdelande instrument',ids,format_func=lambda k:s['assets'][k]['name'])
                amt=st.number_input('Nettoutdelning SEK per enhet',min_value=.000001,value=1.,format='%.6f')
                day=st.date_input('Utdelningsdag')
                if st.form_submit_button('Registrera utdelning för samtliga testböcker'):
                    try: distribution(s,k,amt,day.isoformat()); st.rerun()
                    except ValueError as e: st.error(str(e))
        with st.form('pr_deposit'):
            amount=st.number_input('Ny insättning (SEK)',min_value=0.,value=0.)
            day=st.date_input('Insättningsdatum')
            if st.form_submit_button('Registrera insättning i alla fyra portföljer'):
                try: deposit(s,amount,day.isoformat()); st.rerun()
                except ValueError as e: st.error(str(e))
        with st.expander('Testa omfördelning – ekonomisk jämförelse'):
            if len(ids)>1:
                from_id=st.selectbox('Från befintligt innehav',ids,format_func=lambda k:s['assets'][k]['name'],key='pr_from')
                to_id=st.selectbox('Till befintligt innehav',ids,format_func=lambda k:s['assets'][k]['name'],key='pr_to')
                amount=st.number_input('Kapital att flytta, SEK',min_value=0.,value=1000.,key='pr_move_amount')
                fees=st.number_input('Sammanlagda handelskostnader, SEK',min_value=0.,value=0.,key='pr_move_fee')
                a=st.number_input('Eget scenario: totalavkastning nuvarande innehav %',value=0.,step=1.,key='pr_return_from')
                b=st.number_input('Eget scenario: totalavkastning nytt innehav %',value=0.,step=1.,key='pr_return_to')
                if from_id==to_id: st.info('Välj två olika innehav.')
                elif amount>s['books']['actual']['positions'].get(from_id,0)*s['marks'][from_id]['price']: st.warning('Beloppet överstiger innehavets nuvarande värde.')
                elif fees>amount or min(a,b)<-100: st.warning('Ogiltigt scenario.')
                else:
                    keep=amount*(1+a/100); moved=(amount-fees)*(1+b/100)
                    st.metric('Scenario: extra ekonomiskt värde',kr(moved-keep))
                    st.caption('Hypotetiska, egna antaganden i samma tidshorisont; ingen automatisk prognos. Hela portföljens risk och exponering måste också bedömas.')
            else: st.info('Minst två instrument krävs.')
        st.caption('Skugga och index köper fraktioner utan kostnad som teoretisk jämförelse. Registrera nya flöden på rätt datum innan affärer. Utdelningar registreras manuellt; använd rätt innehav vid utdelningstillfället.')
        st.dataframe(pd.DataFrame(s['journal']),hide_index=True,use_container_width=True)
    with tabs[2]:
        st.subheader('Omvärldsbevakning')
        st.markdown('[IMF – World Economic Outlook](https://www.imf.org/en/Publications/WEO/) · [Världsbanken – råvaror](https://www.worldbank.org/en/research/commodity-markets) · [Riksbanken](https://www.riksbank.se/) · [EIA – energi](https://www.eia.gov/outlooks/steo/)')
        st.caption('Kursbaserade marknadsindikatorer, inte råvaruprisprognoser. USA-symboler är jämförelser, inte verifierade Avanza-produktförslag.')
        if st.button('Hämta marknadsindikatorer',key='pr_macro'):
            result=[]
            with st.spinner('Hämtar indikatorer'):
                for symbol,(name,currency) in WATCH.items():
                    try:
                        h=history('^OMX' if symbol=='OMXS30' else symbol,currency); t=h.get('signal') if h else None
                        result.append({'Marknad':name,'Datum':h['date'] if h else 'Saknas','1 mån %':round(t['r1']*100,1) if t else None,'3 mån %':round(t['r3']*100,1) if t else None,'Trendpoäng':t['score'] if t else None})
                    except Exception: result.append({'Marknad':name,'Datum':'Saknas'})
            st.session_state.pr_macro=result
        if st.session_state.get('pr_macro'): st.dataframe(pd.DataFrame(st.session_state.pr_macro),hide_index=True,use_container_width=True)
        with st.form('pr_candidate'):
            name=st.text_input('Ny kandidat / bransch'); source=st.text_input('Källa / länk'); note=st.text_area('Tes, riskscenario och portföljnytta')
            if st.form_submit_button('Spara bevakningsidé'):
                if not all(x.strip() for x in (name,source,note)): st.error('Fyll i alla fält')
                else: s['candidates'][name]={'date':today(),'source':source,'note':note}; st.rerun()
        for name,c in s['candidates'].items(): st.markdown(f"**{name}** · {c['date']}"); st.write(c['note'],c['source'])
        st.caption('Automatisk djupanalys och prognoser är inte aktiverade i v1.0; källor och teser kan registreras här. Nyheter och tillgängliga nyckeltal kan hämtas per innehav.')
    with tabs[3]:
        st.subheader('Fyra jämförbara portföljer')
        if s['benchmark_pending']:
            st.warning('Index väntar på startkurs på exakt startdatum. Uppdatera kurser eller ange den verifierade justerade SEK-kursen manuellt.')
            with st.form('pr_benchmark'):
                p=st.number_input('Verifierad justerad indexproxykurs SEK',min_value=.000001,value=1.)
                if st.form_submit_button('Aktivera index på startdatum'):
                    try: activate_index(s,p,s['start']); st.rerun()
                    except ValueError as e: st.error(str(e))
        with st.form('pr_snapshot'):
            day=st.date_input('Gemensamt värderingsdatum')
            if st.form_submit_button('Spara jämförelsepunkt'):
                try: snapshot(s,day.isoformat()); st.rerun()
                except ValueError as e: st.error(str(e))
        if s['history']:
            df=pd.DataFrame(s['history']).set_index('date')
            st.line_chart(df[list(BOOKS)].rename(columns=LABELS))
            st.dataframe(df.rename(columns=LABELS),use_container_width=True)
        else: st.info('Inga jämförbara värderingspunkter ännu – inga historiska resultat simuleras.')
        st.caption('En rättvis jämförelse kräver samma värderingsdag, insättningar, korrekta utdelningar och kostnader. Index och skugga är teoretiska; detta är en utvärderingsjournal, inte ett verifierat backtest.')
    st.download_button('Spara ändringar som JSON',json.dumps(s,ensure_ascii=False,indent=2,allow_nan=False),file_name='PortfoljRadar_portfolj.json',mime='application/json',key='pr_save_bottom')
