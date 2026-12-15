"""Experimental multi-day radar. Independent of immediate news alerts."""
from datetime import datetime, timedelta, timezone
from statistics import median
import math
import re
import pandas as pd
from market_context import stamp, TZ

VERSION = "4.4-shadow"
WEIGHTS = {"Nyhetshistorik":30,"Fundamental förändring":25,"Teknisk trend":20,"Volym":15,"Relativ styrka":10}
HORIZONS = (1,3,5,10,20)

def symbol(c):
    ticker = str(c.get("ticker") or "").replace(" ","-")
    return ticker+".ST" if re.fullmatch(r"[A-Za-z0-9.-]+",ticker) else None

def rows_until(rows, now):
    # Only use completed sessions, with a conservative 15-minute delay.
    local = now.astimezone(TZ)
    day = local.date().isoformat()
    end = day if (local.hour,local.minute)>=(17,45) else (local.date()-timedelta(days=1)).isoformat()
    out = {}
    for row in rows:
        try:
            d,h,l,c,v = row
            if d <= end and all(math.isfinite(float(x)) for x in (h,l,c,v)) and h>=c>=l>0 and v>=0:
                out[d] = (d,float(h),float(l),float(c),float(v))
        except (ValueError,TypeError):
            continue
    return sorted(out.values())

def events_asof(cache, state, now):
    # The archived history is incomplete. Use availability, not merely publication,
    # for point-in-time evaluation; collapse same-minute same-company same-kind
    # candidates conservatively even where translation matching failed.
    raw = list(cache.get("events",[]))
    for e in state.values():
        i=e.get("item",{})
        if e.get("superseded_by") or i.get("publication_precision")!="exact":
            continue
        from context_v43 import features
        m=i.get("decision_metrics") or {}
        raw.append(dict(id=i.get("id"), company=i.get("company"), published=i.get("published"),
            first_seen=e.get("first_seen"), title=i.get("title",""), url=i.get("url"),
            kind=i.get("news_type"), direction=i.get("direction"), amount=m.get("amount"),
            currency=m.get("currency"), revenue_pct=m.get("revenue_pct"), features=features(i),
            terms=[], history_only=False))
    groups={}
    for e in raw:
        pub,seen=stamp(e.get("published")),stamp(e.get("first_seen"))
        if not pub or not seen or not (now-timedelta(days=90)<=pub<=now and seen<=now):
            continue
        k=(e.get("company"),pub.strftime("%Y-%m-%dT%H:%M"),e.get("kind"))
        old=groups.get(k)
        if old is None:
            groups[k]=dict(e)
        else:
            # Prefer the actually observed analysis and usable amount; risk wins
            # over bullish classification when translations conflict.
            if (e.get("direction")=="Negativ" and old.get("direction")!="Negativ") or (
                old.get("direction")!="Negativ" and
                (old.get("history_only") and not e.get("history_only") or
                 old.get("direction") in ("Oklar",None) and e.get("direction")=="Positiv")):
                groups[k]=dict(e)
            elif old.get("direction")==e.get("direction"):
                for field in ("revenue_pct","amount","currency"):
                    if old.get(field) is None and (field=="revenue_pct" or old.get("currency")==e.get("currency")):
                        old[field]=e.get(field)
                old["features"]={f:bool(old.get("features",{}).get(f) or e.get("features",{}).get(f)) for f in set(old.get("features",{}))|set(e.get("features",{}))}
    by={}
    for e in groups.values():
        by.setdefault(e.get("company"),[]).append(e)
    return by

def metrics(rows):
    if len(rows)<51:
        return None
    frame=pd.DataFrame(rows,columns=["date","high","low","close","volume"])
    c=frame.close; v=frame.volume; h=frame.high; l=frame.low
    ema9=c.ewm(span=9,adjust=False).mean(); ema21=c.ewm(span=21,adjust=False).mean()
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean().iloc[-1]
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean().iloc[-1]
    rsi=50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    atr=float(tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean().iloc[-1])
    normal=float(v.iloc[-21:-1].median())
    vol=float(v.iloc[-1]/normal) if normal>0 else None
    sustained=float(v.tail(3).mean()/normal) if normal>0 else None
    # MACD is displayed, not scored separately from the EMA trend.
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    close=float(c.iloc[-1]); prior_high=float(h.iloc[-21:-1].max())
    return dict(date=rows[-1][0],close=close,ema9=float(ema9.iloc[-1]),ema21=float(ema21.iloc[-1]),
        sma50=float(c.tail(50).mean()),rsi=float(rsi),atr=atr,macd=float(macd.iloc[-1]),
        ret5=float((close/c.iloc[-6]-1)*100),ret20=float((close/c.iloc[-21]-1)*100),
        date5=rows[-6][0],date20=rows[-21][0],high5=float(h.iloc[-6:-1].max()),high20=prior_high,
        breakout=bool(close>prior_high),rising_lows=bool(l.iloc[-5:].min()>l.iloc[-10:-5].min()),
        relative_volume=vol,sustained_volume=sustained,
        turnover=float((c*v).tail(20).median()),overheated=bool(rsi>80 or (atr>0 and close-float(ema21.iloc[-1])>3*atr)))

def ranking(config, cache, state, now):
    histories=events_asof(cache,state,now)
    universe={}
    for c in config.get("companies",[]):
        s=symbol(c)
        if not c.get("segment_verified") or not s: continue
        m=metrics(rows_until(cache.get("daily_ohlcv",{}).get(s,[]),now))
        if m is not None: universe[s]=(c,m)
    peers={}
    for c,m in universe.values():
        key=(m["date"],m["date5"],m["date20"])
        peers.setdefault(key,[]).append((m["ret5"],m["ret20"]))
    latest_date=max((m['date'] for _,m in universe.values()),default='')
    result=[]
    for s,(c,m) in universe.items():
        news=histories.get(c["name"],[])
        recent=[e for e in news if now-stamp(e["published"])<=timedelta(days=30)]
        pos=[e for e in recent if e.get("direction")=="Positiv"]
        neg=[e for e in recent if e.get("direction")=="Negativ" or any(e.get("features",{}).get(k) for k in ("financing_risk","guidance_down"))]
        orders=[e for e in pos if e.get("kind")=="Order"]
        recurring=sum(bool(e.get("features",{}).get("recurring")) for e in pos)
        expansion=sum(bool(e.get("features",{}).get("expansion")) for e in pos)
        prev=[e for e in news if now-stamp(e["published"])>timedelta(days=30) and e.get("direction")=="Positiv"]
        acceleration=bool(len(pos)>=2 and len(pos)>len(prev)/2)
        n=max(0,min(30,6*len(pos)+3*int(acceleration)+3*int(recurring>0)-8*len(neg)))
        # Fundamental points are event-based proxies, not audited financial ratios.
        ratios=[float(e["revenue_pct"]) for e in orders if isinstance(e.get("revenue_pct"),(float,int)) and math.isfinite(e["revenue_pct"]) and e["revenue_pct"]>=0]
        f=max(0,min(25,4*min(len(orders),3)+4*int(recurring>0)+4*int(expansion>0)+min(5,round(sum(ratios)/2))-8*len(neg)))
        t=6*int(m["close"]>m["ema21"] and m["ema9"]>m["ema21"])+4*int(m["close"]>m["sma50"])+6*int(m["breakout"])+4*int(m["rising_lows"])
        v=0 if m["relative_volume"] is None else 8*int(m["relative_volume"]>=1.5)+7*int(m["sustained_volume"]>=1.3 and m["ret5"]>0)
        cohort=peers[(m["date"],m["date5"],m["date20"])]
        rel5=m["ret5"]-median(x[0] for x in cohort) if len(cohort)>=20 else None
        rel20=m["ret20"]-median(x[1] for x in cohort) if len(cohort)>=20 else None
        r=0 if rel5 is None else 5*int(rel5>2)+5*int(rel20>3)
        parts=dict(zip(WEIGHTS,(n,f,t,v,r)))
        score=sum(parts.values())
        age=(now.astimezone(TZ).date()-datetime.fromisoformat(m["date"]).date()).days
        risks=[]
        if m["turnover"]<250000: risks.append("Låg medianomsättning (<250 000 kr/dag, approximativ)")
        if age>4 or m["date"]<latest_date: risks.append("För gammal dagsdata jämfört med senaste tillgängliga session")
        if m["overheated"]: risks.append("Överhettning / långt från EMA21")
        if neg: risks.append("Negativa nyheter eller finansieringsrisk")
        if rel5 is None: risks.append("Otillräcklig jämförelsegrupp")
        if not pos: risks.append("Ingen positiv nyhet i tillgängligt 30-dagarsarkiv")
        confirmed=score>=70 and not risks and m["breakout"] and m["relative_volume"] is not None and m["relative_volume"]>=1.5
        stage="Försvagad / risk" if neg else "Bekräftad trend" if confirmed else "Uppbyggnad" if score>=60 else "Identifierad" if score>=50 else "Ingen tydlig potential"
        result.append(dict(company=c["name"],ticker=s,segment=c.get("segment"),score=score,parts=parts,
            stage=stage,confirmed=confirmed,risks=risks,metrics=m,relative5=rel5,relative20=rel20,
            positive30=len(pos),negative30=len(neg),orders30=len(orders),positive90=len(pos)+len(prev),
            news=sorted(recent,key=lambda x:x["published"],reverse=True)[:12]))
    return sorted(result,key=lambda r:(-r["score"],r["company"]))

def outcome(rows, signal_day, horizons=HORIZONS):
    # Research proxy only: entry is next available session's close, not the
    # signal close or an assumed executable intraday price.
    later=[r for r in sorted(rows) if r[0]>signal_day]
    if not later: return {}
    base=later[0][3]
    if base<=0: return {}
    out={}
    for n in horizons:
        if len(later)<=n: continue
        window=later[1:n+1]
        out[str(n)]=dict(return_pct=round((window[-1][3]/base-1)*100,2),
            max_up_pct=round((max(r[1] for r in window)/base-1)*100,2),
            max_down_pct=round((min(r[2] for r in window)/base-1)*100,2))
    return out

def intraday(ticker, now, fetch=None):
    if fetch is None:
        import yfinance as yf
        fetch=lambda s:yf.Ticker(s).history(period="5d",interval="15m",auto_adjust=False,timeout=10)
    frame=fetch(ticker)
    if frame.empty or frame.index.tz is None: return None
    # Bar open + 15-minute bar duration + 15-minute safety margin.
    end=frame.index+pd.Timedelta(minutes=15)
    f=frame.loc[end<=now-timedelta(minutes=15)].sort_index().dropna(subset=["Close","Volume"])
    if f.empty:return None
    last=f.index[-1]+pd.Timedelta(minutes=15)
    c=f.Close
    return dict(bar_end=last.isoformat(),close=float(c.iloc[-1]),
        age_minutes=round((now-last).total_seconds()/60,1),
        ema9=float(c.ewm(span=9,adjust=False).mean().iloc[-1]),
        ema21=float(c.ewm(span=21,adjust=False).mean().iloc[-1]))


def update_journal(cache, old, config, state, now):
    """Daily shadow observations; never send Telegram or execute trades."""
    ranked=ranking(config,cache,state,now)
    day=now.astimezone(TZ).date().isoformat()
    journal=[dict(j) for j in old.get("trend_journal",[]) if j.get("version")==VERSION]
    active=set(old.get("trend_active",[]))
    current={r["ticker"] for r in ranked if r["confirmed"]}
    for r in ranked:
        if r["ticker"] not in current or r["ticker"] in active: continue
        if any(j["ticker"]==r["ticker"] and j["signal_day"]==day for j in journal): continue
        journal.append(dict(version=VERSION,ticker=r["ticker"],company=r["company"],signal_day=day,
            recorded_at=now.isoformat(),score=r["score"],price_asof=r["metrics"]["date"],parts=r["parts"],outcomes={}))
    for j in journal:
        bars=rows_until(cache.get("daily_ohlcv",{}).get(j["ticker"],[]),now)
        # Keep matured observations when the rolling price history drops old bars.
        j["outcomes"]=dict(j.get("outcomes",{}),**outcome(bars,j["signal_day"])) if (
            bars and bars[0][0]<=j["signal_day"]) else j.get("outcomes",{})
    cache["trend_journal"]=journal
    cache["trend_active"]=sorted(current)
    cache["trend_scan"]=dict(version=VERSION,recorded_at=now.isoformat(),symbols=len(ranked),
        confirmed=len(current),candidates=sum(r["score"]>=70 for r in ranked))
    return cache
