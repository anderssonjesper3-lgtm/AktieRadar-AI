"""Separate shadow book. No Telegram transport or broker access."""
from collections import defaultdict
from datetime import datetime,timezone,timedelta
from statistics import mean
from monitor_v69 import ROOT,read,save,histories,minute,stamp,end,MIN,regular,ret,PREFIX
from pattern_v70 import forecast,sample,level

FILE='pattern70_'

def market(now):
    from news_followup import quotes
    frame=quotes('^OMX','1m')
    return [(minute(stamp(t)+MIN),float(p)) for t,p in frame.Close.items()
            if stamp(t).date()==now.date() and stamp(t)+MIN<=now and p>0]

def relative(index,t):
    a=sample(index,t,3);b=sample(index,t-15,3)
    return ret(a,b) if a and b else None

def learn(directory,day):
    scores=defaultdict(list)
    for path in sorted(directory.glob(FILE+'????-??-??.json'))[-61:]:
        if path.stem[-10:]>=str(day):continue
        used=set()
        for card in read(path).values():
            for s in card['versions']:
                key=card['company'],s['pattern']
                result=card.get('results',{}).get(s['recorded'])
                if key in used or not result or 'old' not in result:continue
                used.add(key)
                scores[key[1]].append((result['raw'],result['old']))
    result={}
    for pattern,pairs in scores.items():
        n=len(pairs)
        raw,old=map(mean,zip(*pairs))
        optimum=(old+.1)/(old+raw+.2)
        result[pattern]=(max(.2,min(.8,(11+n*optimum)/(20+n))),n)
    return result

def judge(s,line,ref):
    base=s['base'] or ref
    if not base:return
    # Compare only portions still ahead when the forecast was actually written.
    cutoff=max(s['t'],minute(stamp(s['recorded'])))
    future=[(u,v) for u,v in line if u>cutoff]
    if not future or future[-1][0]<496 or cutoff>=495:return
    move=ret(future[-1][1],base)
    out=dict(actual=move,error=abs(move-s['close']),flat=abs(move),raw=abs(move-s['raw']),
             high=max(ret(p,base) for _,p in future),low=min(ret(p,base) for _,p in future))
    if s['old'] is not None:out['old']=abs(move-s['old'])
    errors=[]
    for t,lo,p,hi,n in s['path']:
        value=sample(future,t,5)
        if value:errors.append(abs(ret(value,base)-p))
    if errors:out['curve']=mean(errors)
    return out

def advance(card,c,series,history,now,index,weights):
    a=stamp(c['start']);stop=end(a)
    versions=card['versions']
    ref=c.get('ref')
    if ref and not card.get('ref'):card['ref']=ref
    if now>=stop:
        if now>=stop+30*MIN and (series.get('closed') or c.get('out')) and not card.get('closed'):
            if not series.get('closed'):
                series=dict(closed=c['out']['close'],line=c['line'])
            line=[(minute(stamp(t)),p) for t,p in series['line']]
            card['results']={s['recorded']:x for s in versions if (x:=judge(s,line,card.get('ref')))}
            card['closed']=series['closed']
        return
    if not versions:
        initial=forecast(c,history,now)
        if initial:
            initial['late']=now>a+10*MIN
            initial['delay']=round((now-stamp(c['published']))/MIN)
            versions.append(initial)
    if not series.get('snapshots'):return
    live=series['snapshots'][-1]
    at=stamp(live['at'])
    if at>now or now-at>20*MIN or (versions and versions[-1]['quote']==live['at']):return
    basis=live.get('ref') or ref
    if not basis:return
    card.setdefault('ref',basis)
    seq=[(minute(stamp(t)),p*100/basis) for t,p in series['line'] if stamp(t)<=at]
    if not seq:return
    s=forecast(c,history,now,live,seq,relative(index,minute(at)),weights)
    if s:
        if versions and versions[-1]['recorded']==s['recorded']:
            s['recorded']=(now+timedelta(microseconds=1)).isoformat()
        if versions:
            previous=next((v for v in reversed(versions) if stamp(v['recorded'])<at and v['base']),None)
            if previous:
                points=[(previous['t'],0)]+[(p[0],p[2]) for p in previous['path']]
                for (u,y),(v,z) in zip(points,points[1:]):
                    if u<s['t']<=v:
                        point=y+(z-y)*(s['t']-u)/(v-u)
                        s['deviation']=ret(live['p'],level(previous['base'],point))
                        s['compared']=previous['recorded']
                        break
        versions.append(s)

def merge(local,remote):
    result=dict(remote)
    for k,item in local.items():
        if k not in remote:result[k]=item;continue
        old=remote[k]
        row=dict(old)
        if item.get('ref') and not row.get('ref'):row['ref']=item['ref']
        unique={s['quote']:s for s in reversed(sorted(old['versions']+item['versions'],key=lambda x:stamp(x['recorded'])))}
        row['versions']=sorted(unique.values(),key=lambda x:stamp(x['recorded']))
        if item.get('closed') or old.get('closed'):
            row.update(closed=old.get('closed') or item['closed'],results={**item.get('results',{}),**old.get('results',{})})
        result[k]=row
    return result

def run(directory=ROOT,clock=lambda:datetime.now(timezone.utc),fetch=market):
    now=stamp(clock());day=now.date()
    status=dict(updated=0,failed=0,curves=0)
    if not regular(now) or now.hour>=21:return status
    events=read(directory/('shadow68_'+str(day)[:7]+'.json'))
    data=read(directory/(PREFIX+str(day)+'.json'))
    path=directory/(FILE+str(day)+'.json')
    book=read(path)
    eligible={k:c for k,c in events.items() if stamp(c['start']).date()==day and c.get('model_ok')
              and (k in data or c.get('sent') or c.get('sent68') or c['route']!='Övrig' or c.get('observed_rise'))
              and not book.get(k,{}).get('closed')}
    if not eligible:return status
    history=histories(directory,now)
    scores={(c['company'],stamp(c['start']).date()):c.get('news') for c in events.values() if c.get('model_ok') and stamp(c['start']).date()<day}
    for h in history:h['news']=scores.get((h['company'],h['known'].date()))
    weights=learn(directory,day)
    index=[]
    if data and now<end(now):
        try:index=fetch(now)
        except Exception:pass
    status['index']=bool(index)
    for k,c in eligible.items():
        try:
            card=book.get(k) or dict(company=c['company'],kind=c['kind'],title=c['title'],news=c['news'],
                start=c['start'],published=c['published'],restricted=c['restricted'],versions=[])
            count=len(card['versions'])
            advance(card,c,data.get(k,{}),history,stamp(clock()),index,weights)
            if card['versions']:
                book[k]=card
                status['updated']+=len(card['versions'])>count
                status['curves']+=1
        except Exception as exc:
            print('7.0',c['company'],type(exc).__name__)
            status['failed']+=1
    if book:save(path,book)
    status['insufficient']=len(eligible)-status['curves']-status['failed']
    return status
