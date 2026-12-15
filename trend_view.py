"""Independent Streamlit view; no Telegram or order execution."""
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import Request,urlopen
import pandas as pd
import streamlit as st
from trend_radar import ranking,intraday,VERSION

@st.cache_data(ttl=900,show_spinner=False)
def history_snapshot():
    url="https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/market_history.json"
    with urlopen(Request(url+"?v="+str(int(datetime.now(timezone.utc).timestamp()//900)),headers={"User-Agent":"AktieRadar-Streamlit"}),timeout=15) as response:
        raw=response.read(40_000_001)
    if len(raw)>40_000_000: raise ValueError("Historikfil för stor")
    data=json.loads(raw)
    if not isinstance(data,dict) or not isinstance(data.get("daily_ohlcv"),dict): raise ValueError("Ogiltig historik")
    return data

@st.cache_data(ttl=900,show_spinner=False)
def ranked(config,cache,state,asof):
    return ranking(config,cache,state,asof)

@st.cache_data(ttl=900,show_spinner=False)
def live_detail(ticker):
    return intraday(ticker,datetime.now(timezone.utc))

def render_trend(config,state):
    st.header("📈 Trendradar 4.4 – testläge")
    st.caption("2–20 börsdagar · Separat från snabbradarn · Inga Telegramnotiser eller automatiska affärer")
    st.info("Experimentell rangordning, inte sannolikhet för uppgång. Historiken är ofullständig; fundamentalpoängen är en nyhetsbaserad proxy.")
    if st.button("Uppdatera trendradar"):
        history_snapshot.clear()
        ranked.clear()
        live_detail.clear()
        st.rerun()
    try:
        cache=history_snapshot()
    except Exception:
        try:
            cache=json.loads(Path(__file__).with_name("market_history.json").read_text())
        except (OSError,ValueError):
            st.warning("Historik saknas.");return
        st.warning("Visar lokal reservhistorik; kontrollera datum.")
    now=datetime.now(timezone.utc)
    asof=now.replace(minute=now.minute//15*15,second=0,microsecond=0)
    with st.spinner("Beräknar trendpoäng från sparade dagskurser"):
        results=ranked(config,cache,state,asof)
    a,b,c=st.columns(3)
    a.metric("Analyserade symboler",len(results))
    b.metric("Trendpoäng ≥70",sum(r["score"]>=70 for r in results))
    c.metric("Bekräftade",sum(r["confirmed"] for r in results))
    st.caption("Historik skapad: "+str(cache.get("generated_at","saknas"))+" · jämförelse mot medianen av tillgängliga aktier med samma kursdatum, inte officiellt index")
    minscore=st.slider("Minsta trendpoäng",0,100,50)
    query=st.text_input("Sök bolag eller ticker")
    rows=[r for r in results if (query.casefold() in (r["company"]+" "+r["ticker"]).casefold() if query else r["score"]>=minscore)]
    if not rows: st.write("Inga kandidater i filtret.")
    for r in rows[:50]:
        m=r["metrics"]
        with st.expander(f'{r["score"]}/100 · {r["company"]} · {r["stage"]}'):
            st.caption("Senaste kompletta dagsstapel: "+m["date"])
            st.write(f'Kurs: {m["close"]:.2f} kr · 5 dagar: {m["ret5"]:+.1f}% · 20 dagar: {m["ret20"]:+.1f}%')
            st.write(f'Positiva unika nyheter 30/90 dagar: {r["positive30"]}/{r["positive90"]} · order 30 dagar: {r["orders30"]}')
            st.table(pd.DataFrame([{"Del":k,"Poäng":v} for k,v in r["parts"].items()]))
            st.write(f'EMA9 {m["ema9"]:.2f} · EMA21 {m["ema21"]:.2f} · SMA50 {m["sma50"]:.2f} · RSI14 {m["rsi"]:.1f} · ATR14 {m["atr"]:.2f}')
            st.write(f'5-/20-dagarshögsta före senaste dag: {m["high5"]:.2f} / {m["high20"]:.2f}')
            st.write("Relativ dagsvolym: "+(f'{m["relative_volume"]:.2f}×' if m["relative_volume"] is not None else "saknas"))
            if r["relative5"] is not None: st.write(f'Relativ 5-dagarsstyrka: {r["relative5"]:+.1f} procentenheter')
            for risk in r["risks"]: st.warning(risk)
            for e in r["news"]:
                st.write(str(e.get("published",""))[:10]+" · "+str(e.get("title","")))
                if str(e.get("url","")).startswith("https://"): st.link_button("Originalnyhet",e["url"])
    if results:
        ticker=st.selectbox("Kontrollera fördröjd 15-minuterskurs", [r["ticker"] for r in results])
        if st.button("Hämta kurskontroll"):
            try:
                q=live_detail(ticker)
                if q is None: st.warning("Kursdata saknas.")
                else:
                    st.write(f'{ticker}: {q["close"]:.2f} kr · stapelslut {q["bar_end"]} · ålder {q["age_minutes"]} min')
                    st.caption(f'EMA9 {q["ema9"]:.2f} · EMA21 {q["ema21"]:.2f}. Kontroll separat från dagsrankningen; ingen realtidskurs.')
                    if q["age_minutes"]>60: st.warning("Äldre kursdata – kan vara utanför börstid eller fördröjd.")
            except Exception:
                st.warning("Kurskontroll misslyckades; ingen kurs antas.")
    st.subheader("Uppföljning av sparade testsignaler")
    journal=cache.get("trend_journal",[])
    st.caption("Simulerad ingång: nästa börsdags stängning. Utfall före kostnader; inga faktiska affärer. Ingen historisk lönsamhet verifierad.")
    if not journal: st.write("Inga sparade testsignaler ännu.")
    else:
        summary=[]
        for j in journal:
            row={"Bolag":j["company"],"Signaldag":j["signal_day"],"Poäng":j["score"]}
            for n,o in j.get("outcomes",{}).items(): row[n+"d %"]=o.get("return_pct")
            summary.append(row)
        st.dataframe(pd.DataFrame(summary),hide_index=True)
