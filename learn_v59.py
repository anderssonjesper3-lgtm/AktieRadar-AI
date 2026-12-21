"""Nightly collection: public delayed data, isolated from Telegram delivery."""
import json, math
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
from statistics import median
from forecast_v59 import ROOT, WAITS, HORIZONS, stamp, anchor, label, category, symbol, num, TZ
from evaluation_journal import ingest

def read(name,default):
    try:return json.loads((ROOT/name).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default

def write(name,data):
    p=ROOT/name; tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(p)

def bars_for(frame):
    out=[]
    for t,b in frame.iterrows():
        if t.tzinfo is None:continue
        row={key:float(b[key.title()]) for key in ('open','high','low','close','volume')}
        if all(math.isfinite(x) for x in row.values()) and row['volume']>0 and 0<row['low']<=min(row['open'],row['close'])<=max(row['open'],row['close'])<=row['high']:
            out.append(dict(row,t=t.to_pydatetime().astimezone(TZ)))
    return sorted(out,key=lambda r:r['t'])

def measure(bars,target,sign=1):
    if not bars:return None
    post=[b for b in bars if b['t']>=target]
    if not post or len(post)<3 or post[0]['t']-target>timedelta(minutes=10):return None
    p=post[0]['open']; t=post[0]['t']
    fav=[100*sign*((b['high'] if sign==1 else b['low'])/p-1) for b in post]
    adv=[100*sign*((b['low'] if sign==1 else b['high'])/p-1) for b in post]
    path={}
    for h in HORIZONS:
        end=t+timedelta(minutes=h)
        matching=[b for b in post if b['t']+timedelta(minutes=5)<=end]
        if matching and end-(matching[-1]['t']+timedelta(minutes=5))<=timedelta(minutes=5):
            path[str(h)]=round(100*sign*(matching[-1]['close']/p-1),4)
    return dict(max=round(max(0,max(fav)),4),adverse=round(max(0,-min(adv)),4),
        close=round(100*sign*(post[-1]['close']/p-1),4),peak_minutes=(post[fav.index(max(fav))]['t']-t).total_seconds()/60,
        entry=t.isoformat(),entry_price=p,path=path)

def build_case(row,bars,now):
    pub=stamp(row.get('published')); first=row.get('first') or {}
    if not pub or row.get('publication_precision')!='exact' or row.get('superseded_by'):return None
    a=anchor(pub); end=a.replace(hour=17,minute=30,second=0,microsecond=0)
    if now<end+timedelta(minutes=30):return None
    session=[b for b in bars if b['t'].date()==a.date() and time(9)<=b['t'].time()<time(17,30)]
    if not session or session[-1]['t']<end-timedelta(minutes=15):return None
    f=first.get('forecast_v59') or {}
    alert=row.get('alert') or {}; alert_at=stamp(alert.get('at'))
    direction=first.get('direction') if first.get('source')=='first_scan' else None
    score=first.get('news_score') if first.get('source')=='first_scan' else None
    signal_at=stamp(first.get('at')) if first.get('source')=='first_scan' else None
    if alert_at and alert.get('side') in ('BULL','BEAR') and num(alert.get('score')):
        direction='Positiv' if alert['side']=='BULL' else 'Negativ'
        score=alert['score'];signal_at=alert_at
    sign=-1 if direction=='Negativ' else 1
    entries={}
    for w in WAITS:
        v=measure(session,a+timedelta(minutes=w),sign)
        if v:entries[str(w)]=v
    if not entries:return None
    decision=alert_at or stamp(row.get('first_seen'))
    forecast=alert.get('forecast_v59') if alert_at else f
    proxy=measure(session,max(a,decision+timedelta(minutes=5)),sign) if decision and decision.date()<=a.date() else None
    frozen=forecast or {}; predicted=stamp(frozen.get('entry_at'))
    evaluable=bool(predicted and decision and predicted>=max(a,decision+timedelta(minutes=0)) and frozen.get('result') and frozen.get('direction')==direction)
    actual=measure(session,predicted,sign) if evaluable else None
    first60=frozen.get('first60') or {}
    start=stamp(first60.get('entry_at'))
    issued=stamp(frozen.get('at'))
    review=None
    if (alert_at and issued and start and pub<=issued<=alert_at<=start and
            start.date()==a.date() and start>=a and first60.get('model') and
            frozen.get('direction')==direction):
        observed=measure(session,start,sign)
        if observed:
            goal=first60['model']['max']
            price=observed['entry_price']
            hits=[b['t'] for b in session if b['t']>=start and
                  100*sign*((b['high'] if sign==1 else b['low'])/price-1)>=goal-1e-8]
            review=dict(source=first60['source'],entry=observed['entry'],target=goal,
                actual=observed['max'],adverse=observed['adverse'],close=observed['close'],
                close_error=abs(observed['close']-first60['model']['close']),
                hit_bar_start=hits[0].isoformat() if hits and goal>0 else None)
    raw_up=measure(session,max(a,decision+timedelta(minutes=5)),1) if decision and decision.date()<=a.date() else None
    return dict(schema=2,signal_at=signal_at.isoformat() if signal_at else None,id=row['id'],event_key=row.get('event_key'),ticker=row.get('ticker'),segment=f.get('segment') or ('OMXS30' if first.get('omxs30') else first.get('segment')) or 'Okänd',
        kind=f.get('kind') or category({'news_type':first.get('news_type'),'title':row.get('title')}),direction=direction,score=score,
        published=pub.isoformat(),phase='pre' if a>pub else 'intraday',available_at=now.isoformat(),entries=entries,alert=bool(alert_at),
        first60_review=review,proxy=proxy,raw_up=raw_up,forecast=frozen if actual else None,actual=actual,
        expectation=f.get('expectation'),source='Yahoo Finance 5m OHLC; hypothetical entry, no costs')

def audit(cases):
    valid=[c for c in cases if c.get('actual') and c.get('forecast')]
    def report(rows):
        if not rows:return {'n':0}
        errors=[abs(c['actual']['max']-c['forecast']['result']['max']) for c in rows]
        return dict(n=len(rows),mae_max=round(sum(errors)/len(errors),2),
          mae_close=round(sum(abs(c['actual']['close']-c['forecast']['result']['close']) for c in rows)/len(rows),2),
          mae_peak_minutes=round(sum(abs(c['actual']['peak_minutes']-c['forecast']['result']['peak_minutes']) for c in rows)/len(rows),2),
          max_interval_coverage=round(sum(c['forecast']['result']['max_low']<=c['actual']['max']<=c['forecast']['result']['max_high'] for c in rows)/len(rows),3))
    rejected=[c for c in cases if not c.get('alert') and c.get('raw_up')]
    reviews={}
    for source in ('signal','historik'):
        group=[c['first60_review'] for c in cases if (c.get('first60_review') or {}).get('source')==source]
        goals=[x for x in group if x['target']>0]
        if group:
            reviews[source]=dict(n=len(group),positive_targets=len(goals),
                reached=sum(bool(x['hit_bar_start']) for x in goals),
                mae_max=round(sum(abs(x['target']-x['actual']) for x in group)/len(group),2),
                mae_close=round(sum(x['close_error'] for x in group)/len(group),2))
    return dict(first60=reviews,version='5.9',cases=len(cases),evaluated=report(valid),alerts=report([c for c in valid if c['alert']]),
        rejected_forecasts=report([c for c in valid if not c['alert']]),
        by_segment={s:report([c for c in valid if c['segment']==s]) for s in sorted({c['segment'] for c in valid})},
        missed_opportunities=dict(n=len(rejected),max_at_least_2=sum(c['raw_up']['max']>=2 for c in rejected),
          sustained=sum(c['raw_up']['close']>=2 and c['raw_up']['close']>=c['raw_up']['max']/2 for c in rejected)),
        method='Hypothetical OHLC only; not realised profit or validated probability. Rejected = all captured events without confirmed alert.')

def consensus(config,now,yf):
    data=read('consensus_v59.json',{'snapshots':{},'offset':0})
    companies=[c for c in config['companies'] if label(c) in ('OMXS30','Large Cap') and c.get('ticker')]
    companies.sort(key=lambda c:(not c.get('omxs30'),c['ticker']))
    if not companies:return data
    offset=data.get('offset',0)%len(companies); batch=(companies+companies)[offset:offset+min(24,len(companies))]
    for c in batch:
        ticker=symbol(c)
        try:
            t=yf.Ticker(ticker); cal=t.calendar or {}
            dates=cal.get('Earnings Date') or []
            if not isinstance(dates,(list,tuple)) or len(dates)!=1:continue
            d=dates[0].isoformat()[:10]
            if d<=now.astimezone(TZ).date().isoformat():continue
            def val(k):
                v=cal.get(k)
                return float(v) if num(v) else None
            eps,rev=val('Earnings Average'),val('Revenue Average')
            if eps is None and rev is None:continue
            info=t.get_info() or {}; currency=info.get('financialCurrency')
            row=dict(at=now.isoformat(),date=d,eps=eps,revenue=rev,currency=currency,source='Yahoo Finance public earnings calendar')
            old=data['snapshots'].setdefault(ticker,[])
            old.append(row);data['snapshots'][ticker]=old[-24:]
        except Exception as e:print('Consensus unavailable',ticker,type(e).__name__)
    data['offset']=(offset+len(batch))%len(companies);return data

def run():
    import yfinance as yf
    from segment_v58 import augment_config
    now=datetime.now(timezone.utc)
    config=augment_config(read('news_watchlist.json',{'companies':[]}))
    from zone_v63 import audit as zone_audit,training_path
    state=read('news_followup_state.json',{})
    journal=ingest(read('evaluation_journal.json',{'schema':1,'records':{}}),state,config)
    existing=read('forecast_cases_v59.json',{'cases':[]}); cases={c['id']:c for c in existing['cases']}
    # Revisit newly discovered past cases; cap provider requests, retry missing data on later runs.
    rows=sorted(journal['records'].values(),key=lambda r:r.get('first_seen') or '',reverse=True)
    symbols={}
    segments={symbol(c):label(c) for c in config['companies'] if c.get('ticker')}
    for row in rows:
        pub=stamp(row.get('published')); ticker=row.get('ticker')
        if not pub or not ticker or (row['id'] in cases and cases[row['id']].get('schema')==2 and (cases[row['id']].get('direction')!='Positiv' or 'path63' in cases[row['id']])) or row.get('superseded_by') or not timedelta(0)<=now-pub<=timedelta(days=55):continue
        if row.get('publication_precision')!='exact' or now<anchor(pub).replace(hour=18,minute=0,second=0,microsecond=0):continue
        # Old frozen scans predate segment fields; current verified watchlist is a documented proxy.
        first=row.get('first') or {}
        if not first.get('segment') and not first.get('forecast_v59') and ticker in segments:
            first['segment']=segments[ticker]
        symbols.setdefault(ticker,[]).append(row)
    groups=sorted(symbols.items(),key=lambda g:(not any(r.get('alert') for r in g[1]),-max([r.get('first',{}).get('news_score') or 0 for r in g[1]]),g[0]))
    offset=existing.get('offset',0)%max(1,len(groups))
    # Keep room for recent positive events even when the backlog is large.
    priority=[g for g in groups if any((r.get('alert') or {}).get('side')=='BULL'
              or (r.get('first') or {}).get('direction')=='Positiv'
              or cases.get(r['id'],{}).get('direction')=='Positiv' for r in g[1])][:12]
    selected=(priority+[g for g in groups[offset:]+groups[:offset] if g not in priority])[:24]
    for ticker,group in selected:
        try:
            start=min(stamp(r['published']).date() for r in group)-timedelta(days=4)
            frame=yf.Ticker(ticker).history(start=start.isoformat(),end=(now.astimezone(TZ).date()+timedelta(days=1)).isoformat(),interval='5m',auto_adjust=False,raise_errors=True)
            bars=bars_for(frame)
            # Save all distinct captured events for audit; model deduplicates issuer/day.
            for row in sorted(group,key=lambda r:(r.get('alert') or {}).get('at') or r['first_seen']):
                case=build_case(row,bars,now)
                if case:
                    stored=cases.setdefault(case['id'],case)
                    if stored.get('schema')!=2:stored=cases[case['id']]=case
                    from guard_v62 import blocked
                    stored['path63']=None if blocked({'title':row.get('title')}) else training_path(stored,bars,now)
        except Exception as e:print('Price unavailable',ticker,type(e).__name__)
    values=list(cases.values())
    write('forecast_cases_v59.json',dict(version='5.9',cases=values,offset=(offset+len(selected))%max(1,len(groups))))
    from entry_v61 import collect
    from functools import lru_cache
    @lru_cache(maxsize=64)
    def minutes(ticker):
        frame=yf.Ticker(ticker).history(period='5d',interval='1m',auto_adjust=False,timeout=8,raise_errors=True)
        return bars_for(frame)
    report=audit(values)
    prior=read('forecast_audit_v59.json',{})
    old=prior.get('paper61',{})
    report['paper61']=collect(journal['records'].values(),old,now,minutes)
    report['paper_at']=now.isoformat()
    from review_v62 import review
    report['review62']=review(journal['records'].values(),prior.get('review62',{}),now,minutes)
    report['zones63']=zone_audit(state,prior.get('zones63',{}),now,minutes)
    from audit_v64 import collect as audit64
    report['audit64']=audit64(journal['records'].values(),prior.get('audit64',{}),now,minutes)
    write('forecast_audit_v59.json',report)
    write('consensus_v59.json',consensus(config,now,yf))
    print('5.9 collected',len(values),'cases; frozen forecasts evaluated',audit(values)['evaluated'])
if __name__=='__main__':run()
