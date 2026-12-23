"""Intraday decisions. Pure calculations over completed bars, no broker integration."""
from statistics import median, mean
from math import isfinite
from datetime import timedelta
from day_v65 import MIN, end, regular
from reaction_v57 import stamp
from zone_v63 import ref_before

COST=.30
MAX_AGE=20
BUY='Möjligt entréläge'
SELL='Möjligt säljläge'
WAIT='Avvakta'
WATCH='Bevaka'
MODELS=('Nyhet','Kursmönster','Trend','Återgång','Oförändrat')

def ret(p,b):
    return 100*(p/b-1)

def level(p,r):
    return p*(1+r/100)

def clip(n):
    return max(0,min(100,round(n)))

def quant(xs,q):
    a=sorted(xs)
    x=(len(a)-1)*q
    i=int(x)
    return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(x-i)

def ema(values,n):
    value=values[0]
    for v in values[1:]:value+=2/(1+n)*(v-value)
    return value

def features(seq):
    # Times in minutes from session open. No interpolation over missing trades.
    t,p=seq[-1]
    prices=[v for _,v in seq]
    def delta(m):
        old=next(((u,v) for u,v in reversed(seq) if u<=t-m),None)
        return ret(p,old[1]) if old and t-m-old[0]<=5 else None
    d={str(m):delta(m) for m in (5,15,30,60)}
    high=max(prices)
    recent=[v for u,v in seq if t-u<=15]
    prev=[v for u,v in seq if 15<t-u<=30]
    rising=len(prev)>=2 and len(recent)>=2 and min(recent)>min(prev)
    falling=len(prev)>=2 and len(recent)>=2 and max(recent)<max(prev)
    fast,slow=ema(prices,9),ema(prices,21)
    gap=ret(p,high)
    bounce=ret(p,min(recent))
    trend=ret(fast,slow)
    m15=d['15'] or 0
    if gap<=-5 and (m15<=-1 or trend<-.5):pattern='Kraftigt fall'
    elif gap<=-1 and bounce>=.5 and rising and m15>0:pattern='Rekyl med återhämtning'
    elif m15>=1 and rising and gap>-.8 and min(prices[prices.index(high):])<.98*high:pattern='Andra uppgångsvågen'
    elif rising and trend>0 and m15>0:pattern='Stabil uppgång'
    elif falling and trend<0:pattern='Avtagande styrka'
    else:pattern='Sidledes eller oklart'
    return dict(delta=d,fast=fast,slow=slow,draw=gap,bounce=bounce,pattern=pattern,
                trend=trend,rising=rising,change=ret(p,100),last=t,price=p)

def peers(history,c,minute):
    """Align the clocks for morning news and the time since news for intraday events."""
    a=stamp(c['start']);pub=stamp(c['published'])
    start=(a.hour-9)*60+a.minute+a.second/60
    result=[]
    for h in history:
        if h['known']>=pub or h['phase']!=c['phase']:continue
        point=minute if c['phase']=='pre' else h['start']+minute-start
        if abs(point-minute)>75:continue
        seq=h['seq']
        pre=[x for x in seq if x[0]<=point]
        post=[x for x in seq if x[0]>point]
        if (len(pre)<5 or len(post)<3 or point-pre[-1][0]>10 or post[0][0]-point>10
            or 510-post[-1][0]>15):continue
        f=features(pre);p=f['price']
        future=[(u-point,ret(v,p)) for u,v in post]
        hi=max(future,key=lambda x:x[1]);lo=min(future,key=lambda x:x[1])
        result.append(dict(f,company=h['company'],kind=h['kind'],segment=h['segment'],
                           known=h['known'],curve=future,high=max(0,hi[1]),low=min(0,lo[1]),
                           peak=hi[0],bottom=lo[0],close=future[-1][1]))
    return sorted(result,key=lambda r:r['known'])

def distance(f,h):
    return (abs(f['change']-h['change'])*.45+abs(f['draw']-h['draw'])*.7+
            abs(f['trend']-h['trend'])+sum(abs((f['delta'][k] or 0)-(h['delta'][k] or 0))*.3
                                         for k in ('15','30','60')))

def predictions(f,pool):
    match=[h for h in pool if h['kind']==f['kind'] or (f.get('segment') and h['segment']==f['segment'])]
    near=sorted(pool,key=lambda h:distance(f,h))[:15]
    # The formulas use only observations up to the given time.
    momentum=max(-2,min(2,.35*(f['delta']['15'] or 0)+.65*f['trend']))
    reversal=max(-2,min(2,-.25*(f['delta']['30'] or 0)-.5*f['trend']))
    return [median(h['close'] for h in (match if len(match)>=4 else pool)),
            median(h['close'] for h in near[:8]),momentum,reversal,0.],near

def calibrate(pool):
    errors=[]
    combined=[]
    for_day={}
    def weights(rows):
        if len(rows)<5:return [.15,.2,.1,.1,.45]
        raw=[1/(mean(col)+.25)**2 for col in zip(*rows)]
        return [v/sum(raw) for v in raw]
    for f in pool:
        older=[h for h in pool if h['known'].date()<f['known'].date()]
        if len(older)<5:continue
        estimates,_=predictions(f,older)
        day=f['known'].date()
        if day not in for_day:for_day[day]=weights(errors)
        combined.append(abs(sum(x*y for x,y in zip(estimates,for_day[day]))-f['close']))
        errors.append([abs(x-f['close']) for x in estimates])
    return len(errors),list(map(mean,zip(*errors))) if len(errors)>=5 else [],weights(errors),mean(combined) if combined else None

def first_hits(seq,up,down):
    for _,r in seq:
        if r>=up:return 'up'
        if r<=-down:return 'down'
    return 'none'

def predict69(f,pool):
    if len(pool)<5:return None
    estimates,near=predictions(f,pool)
    count,mae,w,combined=calibrate(pool)
    forecast=sum(a*b for a,b in zip(w,estimates))
    n=len(near)
    # Frequencies of traded minute closes, not promises of order execution.
    stats={}
    for up,down in ((2,2),(3,2),(5,3)):
        hits=[first_hits(h['curve'],up,down) for h in near]
        stats[str(up)]=[hits.count(x) for x in ('up','down','none')]
    peak=median(h['high'] for h in near)
    bottom=median(h['low'] for h in near)
    hi=[h['peak'] for h in near if h['high']>0]
    lo=[h['bottom'] for h in near if h['low']<0]
    path=[]
    for m in (15,30,60,90,120,180,240,300,360):
        if f['last']+m>=500:continue
        ys=[]
        for h in near:
            t,r=min(h['curve'],key=lambda x:abs(x[0]-m))
            if abs(t-m)<=5:ys.append(r)
        if len(ys)>=5:path.append([f['last']+m,*[quant(ys,q) for q in (.25,.5,.75)]])
    residuals=[h['close'] for h in near]
    path.append([510,min(forecast,quant(residuals,.25)),forecast,max(forecast,quant(residuals,.75))])
    return dict(n=n,total=len(pool),models=estimates,weights=w,mae=mae,tests=count,
        close=forecast,high=max(peak,forecast),low=min(bottom,forecast),path=path,first=stats,
        to_high=median(hi) if len(hi)>=4 else None,to_low=median(lo) if len(lo)>=4 else None,
        up=sum(h['high']>=2 for h in near),big=sum(h['high']>=5 for h in near),
        down=sum(h['low']<=-2 for h in near),wins=sum(h['close']>0 for h in near),
        adequate=bool(n>=10 and count>=8 and len({h['company'] for h in near})>=5
                      and len({h['known'].date() for h in near})>=3 and distance(f,near[4])<=6),
        combined=combined,edge=bool(mae and combined<mae[-1]))

def technical(bars,at,start):
    today=[b for b in bars if start<=b['t']<at]
    volume=sum(b['volume'] for b in today)
    vwap=sum((b['high']+b['low']+b['close'])/3*b['volume'] for b in today)/volume
    buckets={}
    for b in bars:
        u=b['t']
        delta=(at.replace(year=u.year,month=u.month,day=u.day)-u)/MIN
        if 0<delta<=15:buckets[u.date()]=buckets.get(u.date(),0)+b['volume']
    current=buckets.pop(at.date(),0)
    rel=current/median(buckets.values()) if len(buckets)>=2 else None
    return dict(vwap=vwap,volume=rel,liquidity=sum(b['volume']*b['close'] for b in today if at-b['t']<=30*MIN),
                trades=sum(at-b['t']<=30*MIN for b in today),support=min(b['low'] for b in today if at-b['t']<=30*MIN))

def observe(c,bars,now,history):
    a=stamp(c['start'])
    if a.date()!=now.date() or not regular(now) or not a<=now<=end(a):return
    bars=sorted((b for b in bars if b['t']+MIN<=now and b['volume']>0 and b['close']>0),key=lambda b:b['t'])
    post=[b for b in bars if a<=b['t']<end(a)]
    if not post:return
    q=post[-1];at=q['t']+MIN
    ref=c.get('ref') or ref_before(stamp(c['published']),bars,1,max_age=10).get('ref')
    base=ref or post[0]['open']
    seq=[((b['t'].hour-9)*60+b['t'].minute+1,100*b['close']/base) for b in post]
    f=features(seq)
    f.update(company=c['company'],kind=c['kind'],segment=c['segment'])
    tech=technical(bars,at,a)
    if f['pattern']=='Stabil uppgång' and tech['volume'] and tech['volume']>=1.5 and f['bounce']>=1:
        f['pattern']='Andra uppgångsvågen'
    model=predict69(f,peers(history,c,f['last'])) if ref and c["model_ok"] and len(post)>=5 and f['last']<495 else None
    p=q['close']
    r=dict(at=at.isoformat(),recorded=now.isoformat(),p=p,basis=base,ref=ref,tech=tech,model=model,
           f=f,bars=len(post),restricted=bool(c['restricted'] or not c['verified'] or not c['model_ok']))
    if model:
        # Keep the levels fixed for this snapshot, including when repriced manually.
        support=median([tech['support'],level(p,model['low']),tech['vwap']])
        high=level(p,model['high']);low=level(p,model['low'])
        ceiling=min(high/1.013,(high+1.5*low)/2.5,support*1.01)
        r.update(buy=[max(low,support*.99),ceiling],sell=[max(p,level(p,.8*model['high'])),high],
                 floor=low,target=high,expected=level(p,model['close']))
    return r

def evaluate(r,now,bid=None,ask=None,fee=COST,holding=None,prior=None):
    if any(v is not None and (not isfinite(v) or v<=0) for v in (bid,ask,holding)) or (ask and bid and bid>ask):
        raise ValueError('Kontrollera priserna. Köpkursen får inte överstiga säljkursen.')
    if not 0<=fee<=10:raise ValueError('Ange en kostnad mellan 0 och 10 %.')
    p=r['p'];at=stamp(r['at']);m=r['model'];f=r['f'];tech=r['tech']
    age=(now-at)/MIN
    out=dict(status=WAIT,score=None,reason='',age=age)
    b=bid or p;buy=ask or p
    if holding:out['pnl']=ret(b,holding)-fee
    if not m:
        out['reason']='För få jämförelser, för kort historik eller nära stängning.'
        return out
    spread=ret(ask,bid) if ask and bid else 0
    cost=fee+spread
    top=ret(r['target'],buy)-cost
    loss=max(.25,-ret(r['floor'],buy)+cost)
    rr=max(0,top)/loss
    odds=100*m['first']['2'][0]/m['n']
    firm=f['pattern'] in ('Rekyl med återhämtning','Stabil uppgång','Andra uppgångsvågen')
    factors=[clip(25*top),odds,clip(40*rr),85 if firm else 15,
             clip(50*(tech['volume'] or 0)+20*(p>=tech['vwap'])),clip(tech['trades']*4-50*spread)]
    score=clip(sum(x*w for x,w in zip(factors,(.25,.20,.20,.15,.10,.10))))
    ceiling=min(r['buy'][1],r['target']/(1+(1+cost)/100),
                (r['target']+1.5*r['floor'])/(2.5*(1+cost/100)))
    out.update(top=top,down=ret(r['floor'],buy)-cost,close=ret(r['expected'],buy)-cost,
               ceiling=ceiling,rr=rr,spread=spread,cost=cost,score=score,parts=factors)
    reason=None
    if age<0 or age>MAX_AGE or now.date()!=at.date():reason='Kursen är för gammal eller tidsstämpeln osäker.'
    elif now>=end(at)-15*MIN:reason='Mindre än 15 minuter till stängning.'
    elif r['restricted']:reason='Riskspärr eller otillräckligt verifierad nyhet. Endast scenario.'
    elif not m['adequate']:reason='För få nära jämförelser eller för få tidigare tester.'
    elif (ask or bid) and abs(ret(ask or bid,p))>2:reason='Aktuellt pris avviker över 2 % från kurvan. Ny mätning behövs.'
    elif tech['trades']<8 or tech['liquidity']<50000 or spread>.8:reason='Gles handel, låg omsättning eller bred spread.'
    if reason:
        out.update(score=None,reason=reason)
        return out
    if prior and b>=prior['sell'][0] and prior['sell'][0]>prior['p'] and (not holding or b>holding):
        out.update(status=SELL,reason='Tidigare sparat målområde nått.',exit_zone=prior['sell'])
    elif prior and ret(b,prior['p'])>=1 and top<.5:
        out.update(status=SELL,reason='Mindre än 0,5 % återstår netto efter uppgång från entrésignalen.',exit_zone=prior['sell'])
    elif holding and b>holding and (top<.5 or f['pattern']=='Avtagande styrka'):
        out.update(status=SELL,reason='Liten kvarvarande potential eller avtagande styrka från din angivna position.')
    elif prior or holding:
        out.update(status=WATCH,reason='Bevakar fortsatt utveckling efter entré.')
        if prior:out['exit_zone']=prior['sell']
    elif not m['edge']:out['reason']='Den viktade prognosen slog inte oförändrad kurs i tidigare tester.'
    elif f['pattern'] in ('Kraftigt fall','Avtagande styrka'):out['reason']='Fallande kurs eller avtagande styrka.'
    elif score>=75 and firm and odds>=50 and rr>=1.5 and top>=1 and r['buy'][0]<=buy<=ceiling and out['close']>0 and now<end(at)-30*MIN:
        out.update(status=BUY,reason='Återstående potential, trend och riskmarginal uppfyller villkoren.')
    else:out.update(status=WATCH,reason='Invänta bättre pris eller tydligare återhämtning.')
    return out
