"""Read-only public shadow assessments, no personal position data."""
import json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from urllib.request import Request,urlopen
import pandas as pd
import streamlit as st
from market_context import stamp,TZ

@st.cache_data(ttl=60,show_spinner=False)
def snapshot():
    url="https://raw.githubusercontent.com/anderssonjesper3-lgtm/AktieRadar-AI/main/exit_shadow_state.json"
    with urlopen(Request(url+"?v="+str(int(datetime.now(timezone.utc).timestamp()//60)),headers={"User-Agent":"AktieRadar-Streamlit"}),timeout=10) as r:
        raw=r.read(8_000_001)
    if len(raw)>8_000_000:raise ValueError("Too large")
    data=json.loads(raw)
    if not isinstance(data.get("entries"),dict):raise ValueError("Invalid snapshot")
    return data

def render_exit():
    st.header("🛡 Smart Exit 4.5 – testläge")
    st.caption("Bevakning av BULL-notiser, inte dina faktiska innehav. Avanza hanterar handel och stop-loss.")
    st.info("Fördröjd data och experimentell bedömning. Ingen Telegram, ingen automatisk försäljning och ingen garanti för avslut.")
    if st.button("Uppdatera exitbedömning"):
        snapshot.clear()
        st.rerun()
    try:
        data=snapshot()
    except Exception:
        try:data=json.loads(Path(__file__).with_name("exit_shadow_state.json").read_text())
        except (OSError,ValueError):
            st.warning("Ingen sparad exitkörning ännu.");return
        st.warning("Visar lokal reservdata.")
    now=datetime.now(timezone.utc)
    generated=stamp(data.get("generated_at"))
    st.caption("Senaste sparade analys: "+(generated.astimezone(TZ).strftime("%Y-%m-%d %H:%M svensk tid") if generated else "saknas"))
    if not generated or now-generated>timedelta(minutes=30):
        st.warning("Exitkörningen är äldre än 30 minuter. Inga aktuella behåll-/exitbesked antas.")
    entries=list(data.get("entries",{}).values())
    st.metric("Automatiskt bevakade bolag",len(entries))
    query=st.text_input("Sök exitbevakning")
    if not entries:st.write("Inga kvalificerade BULL-notiser ännu.")
    for e in sorted(entries,key=lambda x:x.get("latest_signal",""),reverse=True):
        if query.casefold() not in e["company"].casefold():continue
        a=e.get("assessment",{})
        q=a.get("quote",{})
        bar=stamp(q.get("bar_end"))
        fresh=bool(generated and timedelta(0)<=now-generated<=timedelta(minutes=30) and bar and timedelta(minutes=15)<=now-bar<=timedelta(minutes=45))
        status=a.get("status","DATA SAKNAS") if fresh else "DATA SAKNAS / FÖRDRÖJD"
        marker={"BEHÅLL":"🟢","BEVAKA":"🟡","SÄKRA / OMPRÖVA":"🟠","EXIT – OMPRÖVA":"🔴"}.get(status,"⚪")
        with st.expander(f'{marker} {e["company"]} · {status}'):
            st.write(e.get("title",""))
            st.caption("Senaste BULL-notis: "+e.get("latest_signal","")+" · Nyhetspoäng "+str(e.get("news_score","")))
            if a.get("score") is not None:
                st.write(f'Modellpoäng {a["score"]}/100 · Trendpoäng {a["trend_score"]}/100'+("" if fresh else " (historisk bedömning)"))
                st.table(pd.DataFrame([{"Del":k,"Poäng":v} for k,v in a["parts"].items()]))
                st.write(f'Observerad kurs {q["close"]:.2f} kr · stapelslut {q["bar_end"]}')
                st.write(f'Modellreferens {a["reference_close"]:.2f} kr · högsta observerade stängning {a["observed_peak"]:.2f} kr')
                st.write(f'Förändring från modellreferens {a["reference_change_pct"]:+.2f}% (inte din avkastning)')
                st.write(f'Modellens skyddsnivå {a["reference_stop"]:.2f} kr · avstånd från observerad topp {a["distance_pct"]:.2f}%')
                st.caption(f'ATR-multiplikator {a["atr_factor"]}× · dagsdata {a["daily_asof"]}. Referensnivån är inte en aktiv order och kan vara passerad.')
                st.write("Över natten: "+(a["overnight"] if fresh else "Ej aktuell bedömning"))
            elif a.get("last_valid"):
                v=a["last_valid"]
                st.caption("Senast giltiga historiska bedömning: "+v["status"]+" · "+v["bar_end"])
            for reason in a.get("reasons",[]):st.write("• "+reason)
            if not fresh:st.warning("Kontrollera aktuell kurs i Avanza. Ingen aktuell signal.")
    st.caption("Bevakning upp till 28 kalenderdagar per episod. Modellen vet inte om du har köpt eller sålt. Inga privata affärer sparas i GitHub.")
