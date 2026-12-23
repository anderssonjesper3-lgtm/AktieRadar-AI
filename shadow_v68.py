"""Append-only first decisions; subsequent measurements never rewrite selection."""
from collections import defaultdict
from datetime import timedelta
import json
from pathlib import Path
from statistics import median
from archive_v67 import download
from entry_v61 import bar_after
from reaction_v57 import stamp, inputs, anchor
from day_v65 import MIN, end, regular
from radar_v68 import assess, scenario
from zone_v63 import ref_before

PREFIX='shadow68_'
SELECT=('Stark','Explosiv')

def groups(state,now):
    buckets=defaultdict(list)
    for e in state.values():
        i=e.get('item') or {};f=e.get('evaluation_first') or {}
        p=stamp(i.get('published'))
        if (not p or p>now or not i.get('company') or e.get('superseded_by') or
            not stamp(e.get('first_seen')) or f.get('source')!='first_scan'
            or i.get('publication_precision')!='exact'):continue
        # Exact issuer, publication second and shared figures for bilingual releases.
        buckets[(i['company'],p)].append(e)
    for (name,p),entries in buckets.items():
        by_topic=defaultdict(list)
        for e in entries:
            i=e['item'];f=e['evaluation_first']
            k=evidence_kind(i,f)
            by_topic[k].append(e)
        if len(by_topic)==2 and '?' in by_topic and len(entries)==2:
            other=next(k for k in by_topic if k!='?')
            if bilingual(entries):by_topic[other]+=by_topic.pop('?')
        for k,g in by_topic.items():
            key=name+'|'+p.isoformat()+'|'+k
            if len(g)>1 and not bilingual(g):
                for e in g:yield key+'|'+str(e['item'].get('id')), [e]
            else:yield key,g

def evidence_kind(i,f):
    from radar_v68 import evidence
    v=evidence(i,f)
    if v['matched']:return v['kind']
    if 'stämma' in str(f.get('news_type')):return 'Bolagsstämma'
    if 'förvärv' in str(f.get('news_type')).lower():return 'Förvärv'
    if f.get('news_type') in ('Order','Avtal'):return 'Kommersiellt avtal'
    return f.get('news_type') if f.get('news_score') is not None else '?'

def bilingual(group):
    import re
    titles=[e['item']['title'].lower() for e in group]
    if len(set(titles))==1:return True
    figures=[set(re.findall(r'\d+',t)) for t in titles]
    if all(figures) and not set.intersection(*figures):
        if not (any('eur' in t or 'usd' in t for t in titles) and
                any('sek' in t or 'kronor' in t for t in titles)):return False
    return (any(re.search(r'[åäö]|\b(och|om|i|av|med|till|ett|för|tecknar|vinner)\b',t) for t in titles)
            and any(re.search(r'\b(the|and|to|a|an|in|of|for|with|on|signs|wins|receives|from|extends|submits)\b',t) for t in titles))

def update(c,g,now,cases):
    sent=[stamp(e.get(k)) for e in g for k in ('pre_alert_sent','directional_alert_sent')]
    if any(sent):c['sent']=min(t for t in sent if t).isoformat()
    for e in g:
        snap=e.get('pre_alert_snapshot') or {}
        if snap.get('policy')=='news-first-v68':
            c['sent68']=snap['sent_at']
            c['telegram68']=snap['text']
    obs={}
    for e in g:
        for x in e.get('observations',{}).values():
            t=stamp(x.get('bar_end'));checked=stamp(x.get('checked_at'))
            if (t and checked and stamp(c['start'])<t<=checked<=now and t<=end(stamp(c['start']))
                and x.get('baseline_type')=='publication' and x.get('status')=='OK'
                and (x.get('baseline_close') or 0)>0 and (x.get('close') or 0)>0):
                obs[t]=x
    if not obs:return
    t=max(obs);x=obs[t]
    if not c['ref']:c['ref']=x['baseline_close']
    c['samples']=[[u.isoformat(),b['close']] for u,b in sorted(obs.items())]
    c['quote']=[t.isoformat(),x['close'],x.get('relative_volume')]
    for u,b in sorted(obs.items()):
        if pct(b['close'],c['ref'])>=5 and not c.get('observed_rise'):
            c['observed_rise']={'quote':u.isoformat(),'checked':stamp(b['checked_at']).isoformat(),
                                'move':pct(b['close'],c['ref']),'price':b['close']}
    if x.get('opening_price'):c['open']=x['opening_price']
    start=stamp(c['start'])
    if (c.get('first') and not c['replay'] and t>stamp(c['at']) and now-t<30*MIN and
        now<=end(start)-15*MIN and t.isoformat()!=(c.get('later') or {}).get('at')):
        path=[((u-start)/MIN,100*(b['close']/c['ref']-1)) for u,b in sorted(obs.items())]
        model=scenario(c,cases,t,x['close'],path)
        if model:
            model['recorded']=now.isoformat()
            c['later']=model
            c.setdefault('updates',[]).append([now.isoformat(),t.isoformat(),x['close'],model['close'][1],model['peak']])

def outcomes(c,bars,now):
    start=stamp(c['start']);stop=end(start)
    seq=sorted([b for b in bars if b['t']+MIN<=now and b.get('volume',0)>0],key=lambda b:b['t'])
    post=[b for b in seq if start<=b['t']<stop]
    if now<stop+30*MIN or len(post)<3 or post[-1]['t']<stop-15*MIN or post[0]['t']>start+10*MIN:return
    if not c.get('ref'):c['ref']=ref_before(stamp(c['published']),seq,1,max_age=10).get('ref')
    if not c.get('ref'):return
    if not c.get('out'):
        o=dict(close=post[-1]['close'],high=max(b['high'] for b in post),low=min(b['low'] for b in post),
               last=(post[-1]['t']+MIN).isoformat(),n=len(post))
        if c['phase']=='pre' and post[0]['t']==start:o['open']=post[0]['open']
        # Never backdate a shadow decision. Historical simulations stay separate.
        for key,ts in [('old',c.get('sent')),('new',c.get('sent68') or (c['seen'] if c['replay'] else c['at']))]:
            if not ts:continue
            fill=bar_after(post,max(start,stamp(ts)+3*MIN))
            if not fill:continue
            tail=[b for b in post if b['t']>=fill['t']]
            o[key]=dict(at=fill['t'].isoformat(),price=fill['open'],high=max(b['high'] for b in tail),
                        low=min(b['low'] for b in tail),close=tail[-1]['close'])
        c['out']=o
        c['line']=[[(b['t']+MIN).isoformat(),round(b['close'],6)] for b in post]
    if c['route']=='Övrig' and not c.get('sent') and pct(c['out']['high'],c['ref'])<5:return
    sessions=defaultdict(list)
    for b in seq:
        if start<=b['t']<end(b['t']) and b['t'].hour>=9 and regular(b['t']) and now>=end(b['t'])+30*MIN:
            sessions[b['t'].date()].append(b)
    trend=[]
    for day,bs in sorted(sessions.items())[:3]:
        if bs[-1]['t']<end(bs[-1]['t'])-15*MIN:continue
        hi=max(b['high'] for b in bs);lo=min(b['low'] for b in bs);p=bs[-1]['close']
        trough=min(range(len(bs)),key=lambda i:bs[i]['low'])
        draw=pct(lo,max(b['high'] for b in bs[:trough+1]))
        vol=sum(b['volume'] for b in bs)
        trend.append(dict(day=str(day),close=p,high=hi,low=lo,volume=vol,
                     strength=round(100*(p-lo)/(hi-lo)) if hi>lo else None,
                     reclaim=draw<=-2 and pct(p,lo)>=2))
    if len(trend)>len(c.get('trend',[])):c['trend']=trend

def pct(p,b):
    return round(100*(p/b-1),3) if p and b else None

def collect(state,now,directory=Path('.'),fetch=download,limit=3):
    now=stamp(now);cases,_=inputs()
    books={};jobs=defaultdict(list);errors=0
    for key,g in groups(state,now):
        p=stamp(g[0]['item']['published']);a=anchor(p)
        path=directory/(PREFIX+a.strftime('%Y-%m')+'.json')
        if path not in books:
            books[path]=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        book=books[path]
        try:
            if key not in book:
                original=next(((e.get('pre_alert_snapshot') or {}).get('view',{}).get('signal68')
                               for e in g if (e.get('pre_alert_snapshot') or {}).get('policy')=='news-first-v68'),None)
                book[key]=dict(original) if original else assess(g,now,cases)
            c=book[key]
            update(c,g,now,cases)
            last=stamp(c.get('attempt'))
            today=now.date()==a.date()
            if (not c['ticker'] or not regular(a) or now<end(a)+30*MIN or
                (last and now-last<60*MIN)):continue
            if not c.get('out') and c.get('tries',0)<4 and (not c['replay'] or (now-a).days<5):
                jobs[c['ticker']].append((0 if today else 1,c))
            elif c.get('trend') and len(c['trend'])<3 and now>=end(now)+30*MIN and (
                regular(now) and c['trend'][-1]['day']<str(now.date())):
                jobs[c['ticker']].append((2,c))
        except Exception as exc:
            print('6.8 event',type(exc).__name__);errors+=1
    def priority(t):
        return min((p,c.get('tries',0),c['route'] not in SELECT,c['published']) for p,c in jobs[t])
    prices=None
    for ticker in sorted(jobs,key=priority)[:limit]:
        group=jobs[ticker]
        for _,c in group:
            c['attempt']=now.isoformat()
            c['tries']=c.get('tries',0)+1
        try:
            bars=fetch(ticker)
            for _,c in group:
                outcomes(c,bars,now)
                if c.get('trend'):
                    if prices is None:
                        prices=json.loads(Path(__file__).with_name('knowledge_prices_v52.json').read_text(encoding='utf8'))['prices']
                    enrich_trend(c,prices.get(ticker,[]))
        except Exception as exc:
            print('6.8 prices',type(exc).__name__);errors+=1
    for path,book in books.items():
        data=json.dumps(book,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        if not path.exists() or path.read_text(encoding='utf8')!=data:
            tmp=path.with_suffix('.tmp');tmp.write_text(data,encoding='utf8');tmp.replace(path)
    return dict(cards=sum(map(len,books.values())),errors=errors,queued=len(jobs))

def merge(local,remote):
    result=dict(remote)
    for k,c in local.items():
        if k not in remote:result[k]=c;continue
        old=remote[k]
        kept=dict(min((old,c),key=lambda x:stamp(x['at'])))
        for x in (old,c):
            for name in ('ref','sent','open','observed_rise','sent68','telegram68'):
                if x.get(name) and not kept.get(name):kept[name]=x[name]
            if x.get('out') and x['at']==kept['at']:
                kept.update(out=x['out'],line=x['line'])
            for name in ('trend','samples','updates'):
                if len(x.get(name,[]))>len(kept.get(name,[])):kept[name]=x[name]
            if x.get('quote') and stamp(x['quote'][0])>stamp((kept.get('quote') or [kept['published']])[0]):
                kept['quote']=x['quote']
            if x.get('later') and x['at']==kept['at'] and stamp(x['later']['at'])>stamp((kept.get('later') or kept)['at']):
                kept['later']=x['later']
        result[k]=kept
    return result

def next_session(trend,prices):
    """Same ticker's prior sessions with similar close location and daily move.
    Use completed pairs strictly before the first event day. No future labels."""
    if not trend:return None
    history=[b for b in prices if b[0]<trend[0]['day'] and b[5]>0 and b[3]>0 and b[2]>b[3]]
    if len(history)<20:return None
    current=trend[-1]
    strength=current['strength']
    if strength is None or not current.get('base'):return None
    change=pct(current['close'],current['base'])
    peers=[]
    for prev,b,nxt in zip(history,history[1:],history[2:]):
        if abs(100*(b[4]-b[3])/(b[2]-b[3])-strength)>20:continue
        if abs(pct(b[4],prev[4])-change)>max(1.5,abs(change)*.45):continue
        peers.append(pct(nxt[4],b[4]))
    if len(peers)<8:return None
    peers.sort()
    return dict(n=len(peers),median=median(peers),low=peers[len(peers)//4],high=peers[3*len(peers)//4])

def enrich_trend(c,prices):
    trend=c.get('trend',[])
    for j,b in enumerate(trend):
        b['base']=trend[j-1]['close'] if j else c['ref']
        if j==0 and c['phase']!='pre':continue
        if 'next' not in b:b['next']=next_session(trend[:j+1],prices)
        vols=[p[5] for p in prices if p[0]<trend[0]['day'] and p[5]>0][-20:]
        if len(vols)>=10:b['relative']=round(b['volume']/median(vols),2)
