"""Forward-only pattern forecasts. Values in percent of each snapshot's own basis."""
from statistics import median,mean
from math import exp
from intraday_v69 import ret,level,quant,features
from monitor_v69 import minute,stamp,MIN,end

def sample(series,t,tolerance=7):
    return next((v for u,v in reversed(series) if t-tolerance<=u<=t),None)

def dtw(left,right):
    """Five-minute grid, at most two bins of local warp, no extrapolated trades."""
    if len(left)<4 or len(left)!=len(right):return None
    d={0:0}
    for i,x in enumerate(left,1):
        row={}
        for j in range(max(1,i-2),min(i+2,len(right))+1):
            row[j]=abs(x-right[j-1])+min(d.get(j-1,1e9),d.get(j,1e9)+.1,row.get(j-1,1e9)+.1)
        d=row
    return d[len(right)]/len(left)

def shape(a,b,t,u):
    pairs=[(sample(a,t-k,4),sample(b,u-k,4)) for k in range(90,-1,-5)]
    both=[(x,y) for x,y in pairs if x and y]
    if len(both)<max(4,.6*sum(bool(x) for x,y in pairs)):return None
    return dtw([ret(x,both[0][0]) for x,y in both],[ret(y,both[0][1]) for x,y in both])

def classify(seq,vol):
    if len(seq)<5:return 'Inväntar handel'
    f=features(seq)
    t,p=seq[-1]
    old=[v for u,v in seq if u<=t-15]
    early=[v for u,v in seq if u<=seq[0][0]+30]
    if old and min(v for u,v in seq if u>t-15)<min(old) and max(old)>=102 and f['trend']<0:
        return 'Svag studs och ny botten' if f['bounce']>0 else 'Avtagande köptryck'
    if t-seq[0][0]>=60 and max(early)<101 and p>=102 and (f['delta']['15'] or 0)>.4:
        return 'Sen omvärdering'
    if old and max(old)>=102 and f['rising'] and (f['delta']['15'] or 0)>0:
        peak=old.index(max(old))
        if min(old[peak:])<=.985*max(old) and p>=1.01*min(old[peak:]):
            return 'Möjlig andra våg'
    if f['pattern']=='Stabil uppgång':
        return 'Uthålligt köptryck' if vol and vol>=1.3 else 'Gradvis uppgång'
    return f['pattern']

def relatives(c,history,seq,t):
    start=minute(stamp(c['start']))
    rows=[]
    for h in history:
        if h['known']>=stamp(c['published']) or h['phase']!=c['phase']:continue
        s=h['seq']
        if not s or s[-1][0]<495 or s[0][0]-h['start']>20:continue
        offset=h['start']-start
        if abs(offset)>120:continue
        u=t+offset
        pre=[x for x in s if x[0]<=u]
        later=[x for x in s if x[0]>u]
        if len(later)<3:continue
        base=sample(pre,u,10) if seq else 100
        if not base:continue
        match=shape(seq,pre,t,u) if seq else None
        same=h['company']==c['company']
        kind=h['kind']==c['kind']
        w=(1+2*same+1.5*kind+.4*bool(c.get('segment') and c['segment']==h['segment']))*exp(-abs(offset)/100)
        if h.get('news') is not None:w/=1+abs(h['news']-c['news'])/40
        if seq:
            w/=1+abs(seq[-1][1]-base)*.25
            w*=1/(.4+match) if match is not None else .45
            if len(pre)>=5 and features(pre)['pattern']==features(seq)['pattern']:w*=1.35
        curve=[(x,ret(y,base)) for x,y in later]
        rows.append((w,curve,offset,same,kind,match))
    return sorted(rows,key=lambda x:-x[0])[:24]

def weighted(pairs):
    return sum(w*x for w,x in pairs)/sum(w for w,x in pairs)

def forecast(c,history,now,live=None,seq=(),index=None,learning=None):
    a=stamp(c['start'])
    if now>=end(a) or now<stamp(c['published']) or not c.get('model_ok'):return
    t=minute(stamp(live['at'])) if live else minute(a)
    if t>=510:return
    ref=c.get('ref') or (live or {}).get('ref')
    base=live['p'] if live else ref
    rows=relatives(c,history,seq,t)
    vol=live['tech']['volume'] if live else None
    pattern=classify(seq,vol) if live else 'Nyhetsprognos'
    m=live.get('model') if live else None
    strength=0
    if live:
        tech=live['tech'];f=live['f']
        strength=max(-1,min(1,.35*(f['delta']['15'] or 0)+.25*ret(base,tech['vwap'])))
        strength*=min(1.4,max(.6,vol or 1))
        if index is not None:strength-=.25*max(-1,min(1,index))
    weight,n=(learning or {}).get(pattern,(.55,0))
    path=[]
    for x in sorted(set([min(510,t+5),min(510,t+15),*range((t//30+1)*30,510,30),510])):
        pairs=[]
        for w,curve,offset,*_ in rows:
            # Stretch remaining session to the common close. Never compare beyond 17:30.
            target=x+offset*(510-x)/(510-t)
            value=curve[-1][1] if x==510 else sample(curve,target,10)
            if value is not None:pairs.append((w,value))
        if len(pairs)<3:continue
        vals=[v for _,v in pairs]
        lo,hi=quant(vals,.25),quant(vals,.75)
        center=weighted([(w,max(quant(vals,.1),min(quant(vals,.9),v))) for w,v in pairs])
        model=center+strength*min(1,(x-t)/30)*exp(-(x-t)/160)
        other=0
        if m:
            pts=[[t,0]]+[[z[0],z[2]] for z in m['path']]
            for (u,y),(v,z) in zip(pts,pts[1:]):
                if u<x<=v:
                    other=y+(z-y)*(x-u)/(v-u);break
        share=weight if m else (.8 if live else 1)
        pred=share*model+(1-share)*other
        path.append([x,round(lo,4),round(pred,4),round(hi,4),len(vals)])
    if not path or path[-1][0]!=510:return
    highs=[max(curve,key=lambda p:p[1]) for _,curve,*_ in rows]
    lows=[min(curve,key=lambda p:p[1]) for _,curve,*_ in rows]
    peak=max(0,median(y for _,y in highs),pred)
    bottom=min(0,median(y for _,y in lows),pred)
    zones=None
    if live and not live['restricted'] and not c['restricted'] and len(rows)>=10 and 0<=(now-stamp(live['at']))/MIN<=20:
        ceiling=min(peak-1.3,(peak+1.5*bottom)/2.5-.3,0)
        if bottom<ceiling and peak>1.3 and pred>0:
            zones=[level(base,bottom),level(base,ceiling),level(base,.8*peak),level(base,peak)]
    def timing(points,sign):
        times=[(u-t-row[2])*(510-t)/(510-t-row[2]) for (u,y),row in zip(points,rows) if y*sign>0]
        return round(median(times)) if len(times)>=4 else None
    return dict(recorded=now.isoformat(),quote=live['at'] if live else None,t=t,base=base,
                pattern=pattern,vol=vol,index=index,path=path,n=len(rows),same=sum(r[3] for r in rows),
                kind=sum(r[4] for r in rows),shapes=sum(r[5] is not None for r in rows),
                peak=peak,bottom=bottom,peak_min=timing(highs,1),bottom_min=timing(lows,-1),
                wave=sum(y>=2 for _,y in highs),zones=zones,weight=share,trained=n,
                raw=model,old=m['close'] if m else None,close=pred)
