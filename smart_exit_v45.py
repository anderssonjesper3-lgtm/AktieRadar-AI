"""4.5 advisory exit shadow model. No holdings, broker access or Telegram."""
from datetime import datetime, timedelta, timezone
import math
from statistics import median
import pandas as pd
from market_context import stamp,TZ
from trend_radar import ranking,symbol

VERSION="4.5-shadow"
MAX_AGE=45
MAX_DAYS=28
WEIGHTS={"Teknisk trend":25,"Nyhetsbild":25,"Volym":15,"Stödstruktur":15,"Risk":10,"Relativ styrka":10}

def valid(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def candidates(config,state,old,now):
    """One hypothetical watch episode per symbol; only confirmed BULL alerts."""
    mapping={c["name"]:symbol(c) for c in config.get("companies",[]) if c.get("segment_verified")}
    result={}
    for s,e in old.items():
        started=stamp(e.get("started"))
        if started and timedelta(0)<=now-started<timedelta(days=MAX_DAYS) and s in mapping.values():
            result[s]=dict(e)
    for entry in state.values():
        if entry.get("superseded_by"):continue
        item=entry.get("item",{})
        s=mapping.get(item.get("company"))
        if not s:continue
        for key in ("alert_snapshot","pre_alert_snapshot"):
            snap=entry.get(key,{})
            view=snap.get("view",{})
            sent=stamp(snap.get("sent_at"))
            score=view.get("score")
            if not sent or not timedelta(0)<=now-sent<timedelta(days=7) or view.get("side")!="BULL" or not valid(score) or score<50:continue
            if s not in result:
                result[s]=dict(company=item["company"],ticker=s,started=sent.isoformat(),latest_signal=sent.isoformat(),news_score=score,title=view.get("title",item.get("title","")))
            elif sent>stamp(result[s]["latest_signal"]):
                result[s].update(latest_signal=sent.isoformat(),news_score=score,title=view.get("title",item.get("title","")))
            elif not result[s].get("assessment") and sent<stamp(result[s]["started"]):
                result[s]["started"]=sent.isoformat()
    return result

def clean_bars(frame,now):
    if frame is None or frame.empty or frame.index.tz is None:return pd.DataFrame()
    f=frame.sort_index()
    f=f.loc[~f.index.duplicated(keep="last")]
    if not {"Close","High","Low","Volume"}.issubset(f.columns):return pd.DataFrame()
    ends=f.index+pd.Timedelta(minutes=15)
    f=f.loc[ends<=now-timedelta(minutes=15)].dropna(subset=["Close","High","Low","Volume"])
    f=f.loc[(f.Close>0)&(f.High>=f.Close)&(f.Low<=f.Close)&(f.Low>0)&(f.Volume>=0)]
    return f.loc[(f[["Close","High","Low","Volume"]].abs()<float("inf")).all(axis=1)]

def quote_metrics(frame,started,now):
    f=clean_bars(frame,now)
    if len(f)<21:return None
    end=f.index[-1]+pd.Timedelta(minutes=15)
    post=f.loc[f.index>=started]
    if post.empty:return None
    c=f.Close;v=f.Volume
    e9=float(c.ewm(span=9,adjust=False).mean().iloc[-1])
    e21=float(c.ewm(span=21,adjust=False).mean().iloc[-1])
    normal=float(v.iloc[-21:-1].median())
    return dict(bar_end=end.isoformat(),age_minutes=round((now-end).total_seconds()/60,1),
        close=float(c.iloc[-1]),ema9=e9,ema21=e21,
        support=float(f.Low.iloc[-9:-1].min()),resistance=float(f.High.iloc[-9:-1].max()),
        volume_ratio=float(v.iloc[-1]/normal) if normal>0 else None,
        change=float((c.iloc[-1]/c.iloc[-2]-1)*100),
        post_peak=float(post.Close.max()),first_post_close=float(post.Close.iloc[0]),
        session=str(end.astimezone(TZ).date()))

def assessment(entry,trend,q,negative,now,latest_daily=None):
    """Score hold evidence. Stale data never produces an actionable hold/exit."""
    previous=entry.get("assessment") or {}
    reasons=[]
    if not q or not valid(q.get("age_minutes")) or not 15<=q["age_minutes"]<=MAX_AGE:
        return dict(version=VERSION,status="DATA SAKNAS / FÖRDRÖJD",checked_at=now.isoformat(),
            reasons=["Ingen tillräckligt aktuell avslutad 15-minutersstapel."],
            last_valid=previous.get("last_valid"),overnight="Ej bedömt")
    m=(trend or {}).get("metrics",{})
    if not valid(m.get("atr")) or m["atr"]<=0 or not valid(m.get("close")) or m["close"]<=0 or not m.get("date") or m["date"]!=latest_daily or (now.astimezone(TZ).date()-datetime.fromisoformat(m["date"]).date()).days>4:
        return dict(version=VERSION,status="DATA SAKNAS / FÖRDRÖJD",checked_at=now.isoformat(),
            reasons=["Aktuell jämförbar dagsdata/ATR saknas."],last_valid=previous.get("last_valid"),overnight="Ej bedömt")
    close=q["close"]
    # Daily adjusted prices and intraday raw prices must not be mixed in kronor.
    # Convert ATR to relative units, then apply to the observed raw quote.
    atr=close*m["atr"]/m["close"]
    peak=max(q["post_peak"],entry.get("observed_peak",0))
    reference=entry.get("reference_close") or q["first_post_close"]
    tech=15*int(q["ema9"]>q["ema21"] and close>=q["ema21"])+10*int(m["ema9"]>m["ema21"] and m["close"]>m["ema21"])
    trend_score=trend["score"]
    news=0 if negative else min(25,round(entry["news_score"]*0.15+trend_score*0.10))
    vr=q["volume_ratio"]
    vol=0 if vr is None else 10*int(q["change"]>0 and vr>=1.2)+5*int(q["change"]>=0 and vr>=0.8)
    structure=10*int(close>=q["support"])+5*int(close>=q["ema9"])
    liquid=m["turnover"]>=250000
    hot=m["overheated"] or close-q["ema21"]>2.5*atr
    risk=5*int(liquid)+5*int(not hot)
    rel=5*int((trend.get("relative5") or 0)>0)+5*int((trend.get("relative20") or 0)>0)
    parts=dict(zip(WEIGHTS,(tech,news,vol,structure,risk,rel)))
    score=sum(parts.values())
    if negative:reasons.append("Ny negativ bolagsnyhet efter signalen – granska originalkälla.")
    if q["ema9"]<q["ema21"]:reasons.append("Kortsiktigt momentum har försvagats.")
    broken=close<q["support"] and close<q["ema21"] and q["ema9"]<q["ema21"]
    if broken:reasons.append("Kurs under närliggande stöd och EMA21.")
    if hot:reasons.append("Överhettning / förhöjd rekylrisk.")
    if not liquid:reasons.append("Låg medianomsättning; spread och avslut kan avvika.")
    if vr is None:reasons.append("Volymunderlag saknas.")
    if negative or broken:status="EXIT – OMPRÖVA"
    elif score>=75 and liquid and not hot and vr is not None and trend_score>=60 and trend.get("relative5") is not None and trend.get("relative20") is not None:status="BEHÅLL"
    elif score<50 or hot:status="SÄKRA / OMPRÖVA"
    else:status="BEVAKA"
    factor=2.5 if status=="BEHÅLL" else 2.0 if status=="BEVAKA" else 1.5
    # Monotonic hypothetical close-based stop reference. A breached reference
    # remains breached, never reset down or interpreted as actual execution.
    proposed=max(0,peak-factor*atr)
    stop=max(entry.get("reference_stop",0),proposed)
    if close<=stop:
        status="EXIT – OMPRÖVA"
        reasons.append("Observerad kurs vid/under tidigare modellskydd eller ny beräknad nivå.")
    overnight="Överväg endast efter egen riskkontroll" if status=="BEHÅLL" else "Ingen positiv behållbedömning"
    if not reasons:reasons.append("Positiv eller stabil kursstruktur; fortsatt bevakning krävs.")
    last_valid=dict(bar_end=q["bar_end"],close=close,score=score,status=status)
    return dict(version=VERSION,checked_at=now.isoformat(),status=status,score=score,parts=parts,
        trend_score=trend_score,reasons=reasons,overnight=overnight,quote=q,atr_relative_pct=round(100*atr/close,2),
        atr_factor=factor,reference_stop=round(stop,4),observed_peak=peak,reference_close=reference,
        distance_pct=round(100*(peak-stop)/peak,2),reference_change_pct=round(100*(close/reference-1),2),
        last_valid=last_valid,daily_asof=m["date"])

def negative_news(entry,state,now):
    # Also review simultaneous negative notices: a positive alert need not
    # be the only release. Do not treat old headlines as new exits.
    started=stamp(entry["started"])
    for e in state.values():
        i=e.get("item",{})
        pub=stamp(i.get("published"));seen=stamp(e.get("first_seen"))
        if e.get("superseded_by") or i.get("company")!=entry["company"] or not pub or not seen or seen>now:continue
        if started-timedelta(hours=2)<=pub<=now and i.get("direction")=="Negativ":
            return True
    return False

def run(config,cache,state,old,now,fetch):
    tracked=candidates(config,state,old.get("entries",{}),now)
    ranks=ranking(config,cache,state,now)
    by={r["ticker"]:r for r in ranks}
    latest=max((r["metrics"]["date"] for r in ranks),default=None)
    # Fetch all candidates in batches in a separate worker; never block news scans.
    try:frames=fetch(list(tracked)) if tracked else {}
    except Exception:frames={}
    for s,e in tracked.items():
        try:
            q=quote_metrics(frames.get(s),stamp(e["started"]),now)
            e["negative_seen"]=bool(e.get("negative_seen") or negative_news(e,state,now))
            a=assessment(e,by.get(s),q,e["negative_seen"],now,latest)
        except Exception as exc:
            a=dict(version=VERSION,status="DATA SAKNAS / FÖRDRÖJD",checked_at=now.isoformat(),
                reasons=["Analysfel: "+type(exc).__name__],overnight="Ej bedömt",last_valid=(e.get("assessment") or {}).get("last_valid"))
        if "reference_stop" in a:
            for k in ("reference_stop","reference_close","observed_peak"):e[k]=a[k]
        e["assessment"]=a
    return dict(version=VERSION,generated_at=now.isoformat(),entries=tracked,tracked=len(tracked),
        valid=sum(e["assessment"].get("score") is not None for e in tracked.values()))

def download_frames(symbols):
    import yfinance as yf
    frames={}
    for start in range(0,len(symbols),25):
        batch=symbols[start:start+25]
        try:
            f=yf.download(batch,period="1mo",interval="15m",auto_adjust=False,
                group_by="ticker",threads=4,progress=False,timeout=12)
            for s in batch:
                try:frames[s]=f[s] if f.columns.nlevels>1 else f
                except KeyError:pass
        except Exception:continue
    return frames

def main():
    import json
    from pathlib import Path
    from news_scanner import load_config
    from news_followup import load_state
    from market_context import load_cache
    path=Path(__file__).with_name("exit_shadow_state.json")
    old=json.loads(path.read_text()) if path.exists() else {}
    now=datetime.now(timezone.utc)
    result=run(load_config(),load_cache(),load_state(),old,now,download_frames)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    temp.replace(path)
    print("Exit shadow:",result["tracked"],"tracked;",result["valid"],"valid assessments",flush=True)

if __name__=="__main__":main()
