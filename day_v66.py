"""6.6 research model. Combine broad and similar sessions without counting the same event twice."""
from math import log1p
from statistics import mean
from reaction_v57 import stamp, num, weight, family, quantile, target, choose
from day_v65 import MIN, regular, end, points, broader, estimate, distribution, excluded

def ratio(item):
    metrics=item.get('decision_metrics') or {}
    return metrics.get('annual_revenue_pct',metrics.get('revenue_pct'))

def track(c):
    dense=c.get('minutes66') or []
    if dense:return dense
    return sorted((x['elapsed'],x['reaction']) for x in points(c)
                  if num(x.get('elapsed')) and num(x.get('reaction')) and x['reaction']>-100)

def episode(series,offset=0):
    """Early positive high, subsequent pullback and later reclaim. Minute closes only."""
    first=[(u-offset,r) for u,r in series if 0<u-offset<=30]
    later=[(u-offset,r) for u,r in series if 30<u-offset<=120]
    if len(first)<3 or not later or later[-1][0]<115:return None
    peak=max(first,key=lambda v:v[1])
    if peak[1]<=0:return None
    bottom=min(later,key=lambda v:v[1])
    draw=100*((100+bottom[1])/(100+peak[1])-1)
    reclaim=next((u-offset for u,r in series if u-offset>bottom[0] and r>=peak[1]),None)
    return dict(peak=peak,low=bottom,draw=draw,reclaim=reclaim)

def pullbacks(pool):
    events=[]
    for c,y,w in pool:
        case=c.get('original',c)
        path=track(case)
        start=y.get('elapsed',0)
        base=y.get('reaction',0)
        if start:
            path=[(u,100*((100+r)/(100+base)-1)) for u,r in path if u>start]
        e=episode(path,start)
        if not e:continue
        if e['reclaim'] is None and y['close']>=e['peak'][1]:
            e['reclaim']=(end(stamp(c['anchor']))-stamp(c['anchor']))/MIN-start
        events.append((e,w,bool(case.get('minutes66'))))
    dips=[r for r in events if r[0]['draw']<=-2]
    result=dict(sample=len(events),n=len(dips),dense=sum(d for e,w,d in events))
    if len(dips)<3:return result
    from statistics import median
    def med(f):return median(f(e) for e,w,d in dips)
    recovered=[e['reclaim'] for e,w,d in dips if e['reclaim'] is not None]
    result.update(high=med(lambda e:e['peak'][1]),high_min=med(lambda e:e['peak'][0]),
                  low=med(lambda e:e['low'][1]),low_min=med(lambda e:e['low'][0]),
                  draw=med(lambda e:e['draw']),recovered=len(recovered))
    return result

def peers(t,cases,at,reaction=None,path=()):
    if reaction is None:
        candidates=[]
        for c in sorted(cases,key=lambda c:str(c.get('published',''))):
            a,p,k=map(stamp,(c.get('anchor'),c.get('published'),c.get('available_at')))
            y=c.get('total') or {}
            if (not regular(a) or not p or not k or not p<=a<k<t['pub'] or k<end(a)
                    or not c.get('company') or not num(c.get('score')) or c.get('phase')!=t['phase']
                    or c.get('direction')!='Positiv' or not all(num(y.get(key)) for key in ('close','favorable','adverse'))
                    or y['close']<=-100 or y['favorable']<max(0,y['close'])):continue
            delta=abs((end(a)-a-(end(at)-at))/MIN)
            candidates.append((c,y,weight(t,c)**.5/(1+delta/120)))
    else:
        candidates=broader(t,cases,at,reaction)
    unique={}; local=[]; sizes=0; shapes=0
    elapsed=(at-t['anchor'])/MIN
    for c,y,w in candidates:
        key=(c['company'],stamp(c['anchor']).date())
        if key in unique or w<=0:continue
        unique[key]=(c,y,w)
        same=c['company']==t['company']
        kind=bool(t.get('kind') and family(c.get('kind'))==family(t['kind']))
        segment=bool(t.get('segment') and c.get('segment')==t['segment'])
        near=weight(t,c)*(2 if same else 1)*(1.5 if kind else 1)
        u,v=t.get('size66'),c.get('size66')
        if kind and all(num(x) and x>=0 for x in (u,v)):
            near*=2/(1+abs(log1p(u)-log1p(v)))
            sizes+=1
        if reaction is not None:
            # At any checkpoint compare only the parts of both curves known by then.
            near/=1+abs(y['reaction']-reaction)/2
            old=[(a,b) for a,b in track(c['original']) if a<=y['elapsed']]
            diffs=[]
            for minute in (5,15,30,60,120,180,240,360):
                if minute>=min(elapsed,y['elapsed']):continue
                l=[r for m,r in path if minute-5<m<=minute]
                r=[v for m,v in old if minute-5<m<=minute]
                if l and r:diffs.append(abs(l[-1]-r[-1]))
            if diffs:
                near/=1+mean(diffs)/3
                shapes+=1
        if same or kind or segment:local.append((key,near*w))
    if not unique:return [],{}
    sw=sum(w for c,y,w in unique.values())
    sl=sum(w for k,w in local)
    # Reserve at least half the weight for the entire cohort. Dampen tiny subgroups.
    share=min(.5,len(local)/10) if sl else 0
    boost={k:share*w/sl for k,w in local} if sl else {}
    pool=[(c,y,(1-share)*w/sw+boost.get(k,0)) for k,(c,y,w) in unique.items()]
    # Bound single-event influence, redistributing excess proportionally.
    cap=max(.20,1/len(pool))
    pending=list(range(len(pool))); weights=[0.0]*len(pool)
    while pending:
        scale=(1-sum(weights))/sum(pool[i][2] for i in pending)
        heavy=[i for i in pending if pool[i][2]*scale>cap+1e-12]
        if not heavy:
            for i in pending:weights[i]=pool[i][2]*scale
            break
        for i in heavy:
            weights[i]=cap
            pending.remove(i)
    pool=[(c,y,weights[i]) for i,(c,y,w) in enumerate(pool)]
    return pool,dict(n=len(pool),near=len(local),size_n=sizes,shape_n=shapes,
                     own=sum(c['company']==t['company'] for c,y,w in pool),
                     effective=1/sum(w*w for c,y,w in pool))

def predict(t,cases,at,reaction=None,path=()):
    pool,info=peers(t,cases,at,reaction,path)
    if not pool:return None
    def stats(key):return distribution([(c,y[key],w) for c,y,w in pool])
    curve=[]
    for horizon in (15,30,45,60,90,120,180,240,300,360):
        if at+(horizon+10)*MIN>=end(at):continue
        vals=[]
        for c,y,w in pool:
            offset=y.get('elapsed',0)
            future=[(abs(u-offset-horizon),r) for u,r in track(c.get('original',c))
                    if u>offset and abs(u-offset-horizon)<=min(15,horizon/4)]
            if not future:continue
            val=min(future)[1]
            vals.append((c,100*((100+val)/(100+y.get('reaction',0))-1),w))
        if len(vals)>=3 and sum(w for c,v,w in vals)>=.35:
            curve.append((at+horizon*MIN,distribution(vals)))
    close=stats('close')
    close_matches=sum(1 for c,y,w in pool if reaction is None or abs(y['reaction']-reaction)<=5)
    return dict(info,version='6.6',broad=info['near']<5 or info['effective']<4 or close_matches<5,
                scope='Bred och viktad historik',close=close,peak=stats('favorable')[1],
                down=-stats('adverse')[1],path=curve+[(end(at),close)],dip=pullbacks(pool))

def initial(item,now,data):
    if excluded(item):return None
    cases,segments=data
    t=target(item,now,segments)
    if not t or not regular(t['anchor']):return None
    t['size66']=ratio(item)
    m=predict(t,cases,t['anchor'])
    if not m:return None
    return dict(m, path=[[u.isoformat(), values] for u, values in m['path']], start=t['anchor'].isoformat())

def attach(item,now):
    """No network. A forecast failure must never block the original notification."""
    from reaction_v57 import inputs
    try:item['day66']=initial(item,now,inputs())
    except Exception as exc:
        print('6.6 initial unavailable',type(exc).__name__)
        item.pop('day66',None)

def compare(cases,minute):
    seen=set();rows=[];eligible=coverage=0
    for c in sorted(cases,key=lambda c:str(c.get('published',''))):
        a,p=stamp(c.get('anchor')),stamp(c.get('published'))
        if not regular(a) or not p or c.get('direction')!='Positiv' or not num(c.get('score')):continue
        key=(c['company'],a.date())
        if key in seen:continue
        t=dict(c,anchor=a,pub=p)
        y=c.get('total') or {}
        if minute:
            xs=[x for x in points(c) if abs(x['elapsed']-minute)<=5]
            if not xs:continue
            y=min(xs,key=lambda x:abs(x['elapsed']-minute))
            at=a+y['elapsed']*MIN
            if at>end(at)-15*MIN:continue
            old=estimate(t,cases,at,y['reaction'],True)
            new=predict(t,cases,at,y['reaction'],[(u,r) for u,r in track(c) if u<=y['elapsed']])
        else:
            pool,_=choose(t,cases)
            old=None
            if pool:
                old=dict(close=distribution([(c,x['close'],w) for c,x,w in pool]),
                         peak=quantile([(x['favorable'],w) for c,x,w in pool],.5))
            new=predict(t,cases,a)
        seen.add(key);eligible+=1
        if not new:continue
        coverage+=1
        if old:rows.append([abs(m['close'][1]-y['close']) for m in (old,new)]
                           +[abs(y['close'])]+[abs(m['peak']-y['favorable']) for m in (old,new)])
    return dict(n=len(rows),eligible=eligible,coverage=coverage,errors=[mean(x) for x in zip(*rows)])
