import json, math, statistics as stats
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
import yfinance as yf
TZ=ZoneInfo('Europe/Stockholm')
def stamp(v):
    try:
        x=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return x.astimezone(TZ) if x.tzinfo else None
    except: return None
def read(p):return json.load(open(p))
cfg={c['name']:c for c in read('news_watchlist.json')['companies']}
journal=read('evaluation_journal.json')['records']
state=read('news_followup_state.json')
events={}; anynews=defaultdict(set)
def add(company,pub,prec,score,direction,ticker,title,priority):
    p=stamp(pub)
    if not company or not p:return
    anynews[company].add(p.date())
    if prec!='exact' or not isinstance(score,(int,float)) or score<50 or direction not in ('Positiv','Negativ'):return
    c=cfg.get(company,{})
    ticker=ticker or (str(c.get('ticker','')).replace(' ','-')+'.ST' if c.get('ticker') else None)
    if not ticker:return
    k=(company,p)
    if k not in events or priority>events[k]['priority']:
        events[k]=dict(company=company,p=p,score=score,side=direction,ticker=ticker,title=title,segment=c.get('segment','Okänd'),priority=priority)
for r in journal.values():
    if r.get('superseded_by'):continue
    f=r.get('first') or {}
    add(r.get('company'),r.get('published'),r.get('publication_precision'),f.get('news_score'),f.get('direction'),r.get('ticker'),r.get('title'),2)
for r in state.values():
    if r.get('superseded_by'):continue
    i=r.get('item') or {}; f=r.get('evaluation_first') or {}
    add(i.get('company'),i.get('published'),i.get('publication_precision'),f.get('news_score',i.get('news_score')),f.get('direction',i.get('direction')),None,i.get('title'),1)
events=list(events.values())
now=datetime.now(TZ); events=[e for e in events if e['p']<=now and now-e['p']<=timedelta(days=45)]
# Collapse same-company releases less than 10 minutes apart; earliest distinct release.
events.sort(key=lambda e:e['p'])
seen={}; dedup=[]
for e in events:
    if e['company'] in seen and e['p']-seen[e['company']]<timedelta(minutes=10):continue
    seen[e['company']]=e['p'];dedup.append(e)
events=dedup
print('UNIVERSE',len(events),'tickers',len(set(e['ticker'] for e in events)), 'dates',str(min(e['p'] for e in events)),str(max(e['p'] for e in events)),flush=True)
start=min(e['p'].date() for e in events)-timedelta(days=15);end=now.date()+timedelta(days=1)
tickers=sorted(set(e['ticker'] for e in events))
def dl(ticker,interval='5m',startdate=start):
    out=[]
    try:
        f=yf.Ticker(ticker).history(start=startdate.isoformat(),end=end.isoformat(),interval=interval,auto_adjust=False,timeout=15,raise_errors=True)
        for t,r in f.iterrows():
            if t.tzinfo is None:continue
            t=t.to_pydatetime().astimezone(TZ)
            if not time(9)<=t.time()<time(17,30):continue
            close=float(r.Close);vol=float(r.Volume)
            if math.isfinite(close) and close>0 and math.isfinite(vol) and vol>=0:
                out.append((t,close,vol))
        return ticker,sorted(out)
    except Exception as e:
        print('DATA_ERROR',ticker,interval,str(e)[:180],flush=True);return ticker,[]
with ThreadPoolExecutor(max_workers=5) as ex: data=dict(ex.map(dl,tickers))
print('DATA_COVERAGE',sum(bool(v) for v in data.values()),len(data),flush=True)
def floor(t,interval):
    return t.replace(minute=t.minute//interval*interval,second=0,microsecond=0)
def measure(bars,t,window=30,interval=5):
    # Bars are open-timestamped. Only completed bars before publication (or control) are used.
    end=floor(t,interval); begin=end-timedelta(minutes=window)
    if begin.date()!=end.date() or begin.time()<time(9) or end.time()>time(17,30):return None
    step=timedelta(minutes=interval)
    valid=[b for b in bars if b[0].date()==end.date() and b[2]>0 and b[0]+step<=end]
    prev=[b for b in valid if b[0]+step<=begin]
    post=[b for b in valid if begin<=b[0] and b[0]+step<=end]
    if not prev or not post:return None
    age1=(begin-prev[-1][0]-step).total_seconds()/60;age2=(end-post[-1][0]-step).total_seconds()/60
    limit=10 if window>=30 else 5 if window>=15 else max(interval,2)
    if age1>limit or age2>limit:return None
    return dict(ret=100*(post[-1][1]/prev[-1][1]-1),vol=sum(b[2] for b in post),n=len(post),
                first=prev[-1][0].isoformat(),last=(post[-1][0]+step).isoformat(),baseline=prev[-1][1],close=post[-1][1])
def controls(e,bars,t,window,interval=5):
    days=sorted({b[0].date() for b in bars if b[0].date()<t.date() and b[0].date() not in anynews[e['company']]},reverse=True)[:10]
    result=[]
    for day in days:
        tt=datetime.combine(day,t.timetz(),TZ)
        m=measure(bars,tt,window,interval)
        if m:result.append(m)
        if len(result)>=5:break
    return result
def analyze(e,bars,interval=5):
    p=e['p']; phase='intraday' if p.weekday()<5 and time(9)<=p.time()<time(17,30) else 'pre_or_after'
    if phase!='intraday':return dict(phase=phase)
    sign=1 if e['side']=='Positiv' else -1
    out=dict(phase=phase)
    for w in (5,15,30):
        m=measure(bars,p,w,interval)
        if not m:continue
        ref=controls(e,bars,p,w,interval)
        m['aligned']=m['ret']*sign
        m['controls']=[dict(ret=c['ret'],aligned=c['ret']*sign,vol=c['vol']) for c in ref]
        if len(ref)>=2:
            med=stats.median(c['vol'] for c in ref)
            m['volume_ratio']=m['vol']/med if med else None
            m['control_med_aligned']=stats.median(c['ret']*sign for c in ref)
        out[str(w)]=m
    return out
# Two-minute data provide a finer view without the short 1m retention window.
with ThreadPoolExecutor(max_workers=5) as ex: data2=dict(ex.map(lambda t:dl(t,'2m'),tickers))
print('DATA_COVERAGE_2M',sum(bool(v) for v in data2.values()),len(data2),flush=True)
rows=[]
for e in events:
    a=analyze(e,data2.get(e['ticker'],[]),2)
    a5=analyze(e,data.get(e['ticker'],[]),5)
    rows.append({**{k:v for k,v in e.items() if k!='priority'},'p':e['p'].isoformat(),**a,'fallback5':a5})
# Focused recent 1-minute analysis only within Yahoo's seven-day data horizon.
recent=[e for e in events if e['p'].date()>=now.date()-timedelta(days=5) and e['p'].weekday()<5 and time(9)<=e['p'].time()<time(17,30)]
fine=[]
for ticker in set(e['ticker'] for e in recent):
    _,bars=dl(ticker,'1m',now.date()-timedelta(days=5))
    for e in recent:
        if e['ticker']!=ticker:continue
        p=e['p']
        series=[{'time':t.strftime('%H:%M'),'close':c,'volume':v} for t,c,v in bars if e['company']=='Cell Impact' and p-timedelta(minutes=35)<=t<p+timedelta(minutes=10)]
        fine.append({'company':e['company'],'p':p.isoformat(),'side':e['side'],'score':e['score'],'analysis':analyze(e,bars,1),'series':series})
print('RESULT_JSON_BEGIN',flush=True)
print(json.dumps(dict(rows=rows,fine=fine,generated=now.isoformat()),ensure_ascii=False,separators=(',',':')),flush=True)
print('RESULT_JSON_END',flush=True)
with open('pre_news_results.json','w') as f:json.dump(dict(rows=rows,fine=fine,generated=now.isoformat()),f,ensure_ascii=False)
