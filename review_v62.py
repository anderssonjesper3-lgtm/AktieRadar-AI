"""Forward comparison based on first discovery. Never mix with Telegram fills."""
from datetime import timedelta
from entry_v61 import simulate
from forecast_v59 import stamp,anchor,num

def review(records,old,now,fetch,limit=24):
    saved=dict(old)
    seen=set()
    jobs=[]
    for r in sorted(records,key=lambda r:r.get('first_seen') or ''):
        first=r.get('first') or {}
        v=first.get('radar62')
        if not v or first.get('source')!='first_scan':continue
        key=r.get('event_key') or r['id']
        if r.get('superseded_by'):
            if saved.get(key,{}).get('id')==r['id']:saved.pop(key)
            continue
        if key in seen:continue
        seen.add(key)
        t=stamp(r.get('first_seen'))
        if not t or t>now:continue
        score=first.get('news_score')
        if first.get('direction')!='Positiv' or not num(score):continue
        prior=saved.get(key) or {}
        if prior.get('id')!=r['id']:prior={}
        sent=bool(r.get('alert'))
        reasons=list(dict.fromkeys(v['old']+v['reasons']))
        if not sent and not reasons:reasons=['Ingen bekräftad notis · orsak ej loggad']
        row=dict(id=r['id'],company=r['company'],ticker=r.get('ticker'),sent=t.isoformat(),
                 score=score,burst=v['burst'],entry=v.get('entry'),routes=v['routes'],
                 group='Telegram' if sent else 'Parallelltest' if v['shadow'] else 'Bortfiltrerad',
                 reasons=reasons if not sent else [],fills=prior.get('fills',{}),last=prior.get('last',''))
        saved[key]=row
        day=anchor(t)
        if len(row['fills'])==3:row['status']='Uppmätt'
        elif not row['ticker']:row['status']='Symbol saknas'
        elif now<day.replace(hour=18,minute=0,second=0,microsecond=0):row['status']='Väntar på stängning'
        elif now-day>timedelta(days=7):row['status']='Minutdata ofullständig'
        else:
            row['status']='Väntar på minutdata'
            jobs.append(row)
    cache={}
    for row in sorted(jobs,key=lambda x:(x['last'],x['group']!='Parallelltest',x['score']<40,x['sent'])):
        ticker=row['ticker']
        if ticker not in cache:
            if len(cache)>=limit:continue
            try:cache[ticker]=fetch(ticker)
            except Exception:cache[ticker]=[]
        row['last']=now.isoformat()
        row['fills']={**simulate(row,cache[ticker],now),**row['fills']}
        row['status']='Uppmätt' if len(row['fills'])==3 else 'Ofullständig minutdata'
    return saved
