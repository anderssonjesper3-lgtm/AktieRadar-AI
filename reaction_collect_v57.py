"""Offline collection only: completed 1-minute publication-to-close paths.
Runs in the independent knowledge-bank workflow, never before Telegram."""
from datetime import datetime,timedelta,timezone
import json
from reaction_v57 import HISTORY,TZ,stamp,anchor,build_case

def collect(journal,config,now,fetch,history=None,limit=35):
    old=history if history is not None else {'version':'5.7','cases':[]}
    existing={(c.get('company'),stamp(c.get('published'))):c for c in old.get('cases',[])}
    companies={c['name']:c for c in config.get('companies',[]) if c.get('segment_verified') and c.get('name')}
    cache={};added=0
    records=sorted(journal.get('records',{}).values(),key=lambda r:str(r.get('published','')),reverse=True)
    for r in records:
        if r.get('superseded_by') or r.get('publication_precision')!='exact':continue
        pub=stamp(r.get('published')); first=r.get('first') or {}
        company=r.get('company');c=companies.get(company) or {}
        if not pub or not timedelta(0)<=now-pub<=timedelta(days=7) or first.get('direction') not in ('Positiv','Negativ') or not isinstance(first.get('news_score'),(int,float)) or first['news_score']<50:continue
        previous=existing.get((company,pub))
        size=(first.get('features_v50') or {}).get('amount_revenue')
        if previous and size is not None:previous['size66']=size
        if not c or (previous and previous.get('minutes66')):continue
        a=anchor(pub)
        if a.date()>=now.astimezone(TZ).date() and now.astimezone(TZ).hour<18:continue
        ticker=r.get('ticker') or str(c.get('ticker','')).replace(' ','-')+'.ST'
        if not ticker or ticker=='.ST':continue
        key=(ticker,a.date())
        if key not in cache:
            if len(cache)>=limit:continue
            try:cache[key]=fetch(ticker,a.date())
            except Exception:cache[key]=[]
        event=dict(company=company,ticker=ticker,segment=c.get('segment'),published=pub.isoformat(),
                   direction=first['direction'],score=first['news_score'],kind=first.get('news_type'),source='journal_completed_session')
        case=build_case(event,cache[key],now)
        if case and not previous:
            existing[(company,pub)]=dict(case,size66=size)
            added+=1
        elif (case and previous and previous.get('direction')==case['direction']
              and previous.get('ticker')==case['ticker']
              and abs(previous['total']['close']-case['total']['close'])<.01):
            previous['minutes66']=case['minutes66']
    # Retain rolling two-year study; outcome history grows without affecting app scanning.
    cases=[c for c in existing.values() if stamp(c.get('published')) and now-stamp(c['published'])<=timedelta(days=730)]
    cases.sort(key=lambda c:(c['published'],c['company']))
    return dict(version='5.7',source='Completed Yahoo Finance 1-minute sessions; research/retrospective, not live validation',
                generated_at=now.isoformat(),cases=cases,added=added)

def prices(ticker,date):
    import yfinance as yf
    prior=date-timedelta(days=1)
    while prior.weekday()>=5:prior-=timedelta(days=1)
    frame=yf.Ticker(ticker).history(start=prior.isoformat(),end=(date+timedelta(days=1)).isoformat(),
                                   interval='1m',auto_adjust=False,timeout=12)
    out=[]
    for idx,row in frame.iterrows():
        if idx.tzinfo is None:continue
        try:out.append(dict(t=idx.to_pydatetime(),**{k:float(row[k.title()]) for k in ('open','high','low','close','volume')}))
        except (ValueError,TypeError,KeyError):continue
    return out

def main():
    from knowledge_bank_v52 import read
    from news_scanner import load_config
    from evaluation_journal import ingest
    from news_followup import load_state
    cfg=load_config();now=datetime.now(timezone.utc)
    journal=ingest(read('evaluation_journal.json',{'schema':1,'records':{}}),load_state(),cfg)
    old=read(HISTORY.name,{'version':'5.7','cases':[]})
    data=collect(journal,cfg,now,prices,old)
    tmp=HISTORY.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(HISTORY)
    print('Reaction 5.7 cases:',len(data['cases']),'added:',data['added'])

if __name__=='__main__':main()
