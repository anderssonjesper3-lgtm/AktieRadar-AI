"""5.2 offline knowledge bank. No production scoring or notification calls."""
import json, math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import Counter
from evaluation_journal import stamp, TZ

def minute_key(company,published):
    t=stamp(published)
    return (company,t.replace(second=0,microsecond=0).isoformat() if t else str(published))
from forecast_v50 import side
HORIZONS=(1,3,5,10,20)
ROOT=Path(__file__).parent
def read(name,default):
    p=ROOT/name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default
def write(name,obj):
    p=ROOT/name; tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8');tmp.replace(p)
def daily_outcome(bars,sessions,anchor,n,now,benchmark=None):
    """Adjusted next-session OPEN proxy; never includes pre-entry highs/lows."""
    day=anchor.astimezone(TZ).date().isoformat()
    eligible=[d for d in sessions if day<d<now.astimezone(TZ).date().isoformat()]
    if len(eligible)<n:return None
    dates=eligible[:n]
    if any(d not in bars for d in dates):return None
    path=[bars[d] for d in dates]
    if any(len(b)!=6 or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in b[1:]) or not (0<b[3]<=min(b[1],b[4])<=max(b[1],b[4])<=b[2]) or b[5]<=0 for b in path):return None
    entry=path[0][1]
    up=max(0.,max(100*(b[2]/entry-1) for b in path))
    down=min(0.,min(100*(b[3]/entry-1) for b in path))
    ret=100*(path[-1][4]/entry-1)
    out=dict(entry=entry,entry_date=dates[0],end_date=dates[-1],available_at=datetime.fromisoformat(dates[-1]+'T18:00:00').replace(tzinfo=TZ).isoformat(),max_up_pct=up,max_down_pct=down,close_pct=ret,hit_up2=up>=2,hit_down2=down<=-2,first_up_day=next((i+1 for i,b in enumerate(path) if b[2]/entry>=1.02),None),first_down_day=next((i+1 for i,b in enumerate(path) if b[3]/entry<=.98),None),volume=sum(b[5] for b in path),basis='adjusted_next_session_open')
    if benchmark and all(d in benchmark for d in dates):
        a,b=benchmark[dates[0]],benchmark[dates[-1]]
        if a[1]>0:out['market_adjusted_close_pct']=ret-100*(b[4]/a[1]-1)
    return out
def build(journal,archive,prices,intraday,config,now):
    rows={}; names={c['name']:str(c['ticker']).replace(' ','-')+'.ST' for c in config['companies'] if c.get('segment_verified') and c.get('ticker')}
    for r in journal.get('records',{}).values():
        if r.get('superseded_by'):continue
        pub=stamp(r.get('published')); first=r.get('first') or {}; at=stamp(first.get('at'))
        if not pub or pub>now or now-pub>timedelta(days=730):continue
        verified=bool(r.get('publication_precision')=='exact' and first.get('source')=='first_scan' and at and pub<=at<=now)
        rows[str(r['id'])]=dict(id=str(r['id']),event_key=r.get('event_key'),company=r.get('company'),ticker=r.get('ticker') or names.get(r.get('company')),title=r.get('title'),url=r.get('url'),published=r['published'],first_seen=r.get('first_seen'),alert_at=(r.get('alert') or {}).get('at'),at=at.isoformat() if verified else r['published'],features=first.get('features_v50') if verified else None,feature_status='observed_first_scan' if verified else 'unverified',publication_precision=r.get('publication_precision'),source='journal',outcomes={})
    known={minute_key(r['company'],r['published']) for r in rows.values()}
    for e in archive:
        pub=stamp(e.get('published')); key=minute_key(e.get('company'),e.get('published'))
        if not pub or not timedelta(0)<=now-pub<=timedelta(days=730) or key in known:continue
        k=str(e.get('id') or '')
        if not k:continue
        rows[k]=dict(id=k,company=e.get('company'),ticker=names.get(e.get('company')),title=e.get('title'),url=e.get('url'),published=e['published'],first_seen=e.get('first_seen'),at=e['published'],features=None,feature_status='historical_retrieval_not_point_in_time',publication_precision=e.get('publication_precision'),source='archive',outcomes={})
        known.add(key)
    by={s:{b[0]:b for b in v} for s,v in prices.items()}
    benchmark=by.get('^OMX',{})
    # Benchmark sessions are authoritative for the proxy; missing index means abstain.
    sessions=sorted(benchmark)
    seen=set()
    for r in sorted(rows.values(),key=lambda x:(x['source']!='journal',x['published'])):
        key=(r['company'],r.get('event_key') or str(r['published'])[:16])
        if key in seen:r['duplicate']=True;continue
        seen.add(key)
        if r.get('publication_precision')!='exact':continue
        at=stamp(r['at'])
        for n in HORIZONS:
            result=daily_outcome(by.get(r['ticker'],{}),sessions,at,n,now,benchmark)
            if result:r['outcomes'][str(n)+'d']=result
    for case in intraday:
        if case.get('phase')!='initial':continue
        key=case['id'].rsplit(':',2)[0];r=rows.get(key)
        if r and not r.get('duplicate') and r['feature_status']=='observed_first_scan' and stamp(case.get('available_at')) and stamp(case['available_at'])<=now:
            r['outcomes']['60m']=case['outcome']
    usable=[r for r in rows.values() if not r.get('duplicate')]
    counts={h:sum(h in r['outcomes'] for r in usable) for h in ('60m','1d','3d','5d','10d','20d')}
    return dict(version='5.2',generated_at=now.isoformat(),records=rows,coverage=dict(universe=len(set(names.values())),price_symbols=len(set(names.values())&set(prices)),daily_bars=sum(len(v) for v in prices.values()),news=len(usable),duplicates=len(rows)-len(usable),verified_features=sum(r['feature_status']=='observed_first_scan' for r in usable),outcomes=counts,missing={h:len(usable)-n for h,n in counts.items()},training_candidates={h:sum(h in r['outcomes'] and r['feature_status']=='observed_first_scan' for r in usable) for h in counts},benchmark_sessions=len(sessions)))
def run():
    import yfinance as yf
    from news_scanner import load_config
    from backfill_history import backfill
    from news_followup import load_state
    from evaluation_journal import ingest
    now=datetime.now(timezone.utc); config=load_config()
    old=read('knowledge_prices_v52.json',{}); prices=old.get('prices',{})
    symbols=sorted({str(c['ticker']).replace(' ','-')+'.ST' for c in config['companies'] if c.get('segment_verified') and c.get('ticker')})
    offset=int(old.get('offset',0))%max(1,len(symbols)); selected=(symbols[offset:]+symbols[:offset])[:160]
    for i in range(0,len(selected)+1,20):
        batch=(['^OMX']+selected)[i:i+20]
        if not batch:continue
        try:
            frame=yf.download(batch,period='2y',interval='1d',auto_adjust=True,group_by='ticker',threads=4,progress=False,timeout=15)
            for s in batch:
                try:
                    block=frame[s] if frame.columns.nlevels>1 else frame
                    bars=[]
                    for idx,row in block.iterrows():
                        d=idx.date().isoformat();v=[float(row[k]) for k in ('Open','High','Low','Close','Volume')]
                        if d<now.astimezone(TZ).date().isoformat() and all(math.isfinite(x) for x in v) and min(v[:4])>0 and v[4]>=0:bars.append([d,*v])
                    if bars:prices[s]=bars
                except (KeyError,ValueError,TypeError):continue
        except Exception as exc:print('Price batch unavailable',type(exc).__name__)
    write('knowledge_prices_v52.json',dict(prices=prices,offset=(offset+len(selected))%max(1,len(symbols))))
    market=read('market_history.json',{}); archive=read('knowledge_archive_v52.json',{})
    from market_context import archive_events
    events={str(e['id']):e for e in archive.get('events',[])+market.get('events',[]) if e.get('id')}
    events=archive_events(load_state(),list(events.values()))
    events,progress,coverage=backfill(events,now,archive.get('progress'),lookback_days=730)
    events=[e for e in events if stamp(e.get('published')) and timedelta(0)<=now-stamp(e['published'])<=timedelta(days=730)]
    write('knowledge_archive_v52.json',dict(events=events,progress=progress,coverage=coverage))
    journal=ingest(read('evaluation_journal.json',{'schema':1,'records':{}}),load_state(),config)
    cases=read('forecast_v50_cache.json',{}).get('cases',[])
    bank=build(journal,events,prices,cases,config,now)
    from forecast_v55 import audit as audit55
    bank['forecast_audit_v55']=audit55(bank,journal)
    from forecast_v56 import audit as audit56,prepare as prepare56,replay as replay56
    bank['forecast_audit_v56']=audit56(bank,journal,now)
    bank['forecast_replay_v56']=replay56(prepare56(bank,{'events':events},prices),now)
    write('knowledge_bank_v52.json',bank)
    print(json.dumps(bank['coverage'],ensure_ascii=False))
if __name__=='__main__':run()

