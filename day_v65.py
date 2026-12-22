"""Experimental, positive signals only. All returns start at the observed quote.
Close means the last traded minute in the historical regular-session sample.
"""
from datetime import timedelta,time
from statistics import mean
from reaction_v57 import stamp,num,target,choose,quantile,inputs,MIN_CASES,MIN_EFFECTIVE,MIN_COMPANIES
from zone_v63 import excluded

MIN=timedelta(minutes=1)
# Nasdaq Stockholm equity calendar, exclude shortened sessions from the full-day model.
SPECIAL={
    2026:'0101 0105 0106 0402 0403 0406 0430 0501 0513 0514 0619 1030 1224 1225 1231',
    2027:'0101 0105 0106 0325 0326 0329 0430 0505 0506 0625 1105 1224 1231',
}

def regular(t):
    return t and t.weekday()<5 and t.year in SPECIAL and t.strftime('%m%d') not in SPECIAL[t.year].split()

def end(t):
    return t.replace(hour=17,minute=30,second=0,microsecond=0)

def points(c):
    return (c.get('checkpoints') or [])+(c.get('day65') or [])

def sufficient(pairs):
    weights=[w for c,v,w in pairs]
    return (len(weights)>=MIN_CASES and len({c['company'] for c,v,w in pairs})>=MIN_COMPANIES
            and sum(weights)**2>=MIN_EFFECTIVE*sum(w*w for w in weights))

def distribution(pairs):
    values=[(v,w) for c,v,w in pairs]
    return tuple(quantile(values,p) for p in (.25,.5,.75))

def broader(t,cases,at,reaction):
    """App-only reference. One time-matched observation per issuer/session.
    Select by information observable at that time, never by subsequent returns.
    """
    from reaction_v57 import weight
    elapsed=(at-t['anchor'])/MIN
    remaining=(end(at)-at)/MIN
    peers={}
    for c in sorted(cases,key=lambda c:str(c.get('published',''))):
        a,p,known=map(stamp,(c.get('anchor'),c.get('published'),c.get('available_at')))
        if (not regular(a) or not p or not known or not p<=a<known<t['pub']
                or known<end(a) or c.get('direction')!='Positiv' or c.get('phase')!=t['phase']
                or not c.get('company') or not num(c.get('score'))):continue
        key=(c['company'],a.date())
        if key in peers:continue
        choices=[]
        for x in points(c):
            if not all(num(x.get(k)) for k in ('elapsed','reaction','favorable','close','adverse')):continue
            left=(end(a)-a)/MIN-x['elapsed']
            if (left<10 or x['elapsed']<=0 or x['reaction']<=-100 or x['close']<=-100
                    or x['adverse']<0 or x['favorable']<max(0,x['close'])):continue
            # Keep opening and late-day horizons separate, with softer cutoffs.
            if abs(left-remaining)>max(45,remaining*.8) or abs(x['elapsed']-elapsed)>max(10,elapsed*.5):continue
            distance=abs(x['elapsed']-elapsed)/max(10,elapsed*.3)+abs(left-remaining)/max(30,remaining*.4)
            choices.append((distance,x))
        if not choices:continue
        distance,x=min(choices,key=lambda v:v[0])
        w=weight(t,c)**.5/((1+distance)*(1+abs(x['reaction']-reaction)/4))
        if w>0:peers[key]=(dict(c,original=c),x,w)
    return list(peers.values())

def estimate(t,cases,at,reaction,allow_broad=False):
    """Match time since release, trading time left, and observed price change.
    choose also filters future labels and duplicates, weights score, sector list and news family.
    """
    elapsed=(at-t['anchor'])/MIN
    remaining=(end(at)-at)/MIN
    if elapsed<(1 if allow_broad else 10) or remaining<15 or not regular(at):return None
    usable=[]
    for c in cases:
        a=stamp(c.get('anchor'))
        if not regular(a) or not c.get('company') or c.get('direction')!='Positiv':continue
        samples=[]
        for x in points(c):
            if not all(num(x.get(k)) for k in ('elapsed','reaction','favorable','close','adverse')):continue
            left=(end(a)-a)/MIN-x['elapsed']
            if (left<10 or abs(left-remaining)>min(150,max(30,remaining*.6))
                    or abs(x['reaction']-reaction)>5 or x['reaction']<=-100):continue
            samples.append(x)
        if samples:usable.append(dict(c,checkpoints=samples,original=c))
    pool,scope=choose(t,usable,dict(elapsed=elapsed,reaction=reaction))
    broad=not pool and allow_broad
    if broad:
        pool=broader(t,cases,at,reaction)
        scope='Bred historik'
    if not pool:return None
    def stats(key):return distribution([(c,y[key],w) for c,y,w in pool])
    curve=[]
    for horizon in (30,60,120):
        if horizon>=remaining-10:continue
        vals=[]
        for c,y,w in pool:
            future=[x for x in points(c['original']) if num(x.get('elapsed')) and num(x.get('reaction'))
                    and abs(x['elapsed']-y['elapsed']-horizon)<=min(15,horizon/4)]
            if not future:continue
            x=min(future,key=lambda x:abs(x['elapsed']-y['elapsed']-horizon))
            vals.append((c,100*((100+x['reaction'])/(100+y['reaction'])-1),w))
        if sufficient(vals):curve.append((at+horizon*MIN,distribution(vals)))
    close=stats('close')
    return dict(n=len(pool),broad=broad,scope=scope,close=close,peak=stats('favorable')[1],down=-stats('adverse')[1],
                path=curve+[(end(at),close)],up=sum(w for c,y,w in pool if y['close']>0)/sum(w for c,y,w in pool))

def forecast(item,now,at,price,base,manual=False,data=None,allow_broad=False,series66=None):
    now,at=stamp(now),stamp(at)
    def missing(reason):return dict(reason=reason)
    if not now or not regular(now) or not time(9)<=now.time()<time(17,30):
        return missing('Utanför ordinarie heldag')
    reason=excluded(item)
    if reason:return missing(reason)
    cases,segments=inputs() if data is None else data
    t=target(item,now,segments)
    if not t or t['anchor'].date()!=now.date():return missing('Ingen aktuell nyhetstid')
    if not at or at.date()!=now.date() or not 0<=(now-at)/MIN<(3 if manual else 30) or not num(price) or price<=0:
        return missing('Ange aktuell kurs')
    if not num(base) or base<=0:return missing('Referens före nyheten saknas')
    if at<t['anchor']+(1 if allow_broad else 10)*MIN:return missing('Inväntar kurs efter nyheten')
    if now>end(now)-15*MIN:return missing('Mindre än 15 min kvar')
    change=100*(price/base-1)
    if series66 is None:
        model=estimate(t,cases,at,change,allow_broad)
    else:
        from day_v66 import predict,ratio
        t['size66']=ratio(item)
        path=[((u-t['anchor'])/MIN,100*(v/base-1)) for u,v in series66 if t['anchor']<u<=at and num(v) and v>0]
        model=predict(t,cases,at,change,path)
    if not model:return missing('För få jämförbara fall')
    return dict(model,at=at,price=price,base=base,manual=manual,change=change)

def formatted(m,value):
    from news_presentation import pct,price
    p=m['price']*(1+value/100)
    return price(round(p,2 if p>=10 else 4 if p>=.1 else 6))+' · '+pct(value)

def telegram(item,obs,now):
    if obs.get('status')!='OK' or obs.get('baseline_type')!='publication':return []
    checked=stamp(obs.get('checked_at')); at=stamp(obs.get('bar_end'))
    if not at or not checked or not at<=checked<=now:return []
    m=forecast(item,now,at,obs.get('close'),obs.get('baseline_close'),allow_broad=True,series66=[])
    if m.get('reason'):return []
    return [('6.6 grov uppskattning' if m['broad'] else '6.6 test')+' · från kl. '+at.strftime('%H:%M')+' · '+str(m['n'])+' fall',
            'Stängning '+formatted(m,m['close'][1]),'Återstående topp '+formatted(m,m['peak'])]

def replay(cases,minute,allow_broad=True):
    """One historical observation per issuer and day. Only previously available labels."""
    rows=[]; seen=set(); eligible=0; broad=0
    for c in sorted(cases,key=lambda c:c.get('published','')):
        a=stamp(c.get('anchor')); p=stamp(c.get('published'))
        if not regular(a) or not p or c.get('direction')!='Positiv' or not num(c.get('score')):continue
        key=(c['company'],a.date())
        if key in seen:continue
        xs=[x for x in points(c) if num(x.get('elapsed')) and abs(x['elapsed']-minute)<=5 and
            all(num(x.get(k)) for k in ('close','favorable','reaction'))]
        if not xs:continue
        x=min(xs,key=lambda x:abs(x['elapsed']-minute))
        at=a+x['elapsed']*MIN
        if at>end(at)-15*MIN:continue
        seen.add(key);eligible+=1
        m=estimate(dict(c,anchor=a,pub=p),cases,at,x['reaction'],allow_broad)
        if m and m['broad']:broad+=1
        if m:rows.append((abs(x['close']-m['close'][1]),abs(x['close']),abs(x['favorable']-m['peak'])))
    return dict(eligible=eligible,broad=broad,n=len(rows),errors=[mean(v) for v in zip(*rows)])
