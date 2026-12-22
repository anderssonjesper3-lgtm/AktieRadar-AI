"""5.7: descriptive, time- and segment-conditioned intraday reaction estimates.

Publication baseline (previous traded close, or previous session close for
pre-open). Remaining movement uses a timestamped observed price; never a live
quote. Forecasts are not calibrated probabilities or executable trade prices.
"""
import json
import math
from datetime import datetime, timedelta, time, timezone
from functools import lru_cache
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

TZ=ZoneInfo('Europe/Stockholm')
ROOT=Path(__file__).parent
HISTORY=ROOT/'reaction_history_v57.json'
SLOTS=(1,2,3,5,10,15,20,25,30,35,40,50,65,80,120,180,240,360)
MIN_CASES=5
MIN_EFFECTIVE=4
MIN_COMPANIES=3
MAX_QUOTE_AGE=30
SEGMENTS=('Mid Cap','Small Cap','First North','Large Cap','OMXS30')

def num(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def stamp(x):
    try:
        d=x if isinstance(x,datetime) else datetime.fromisoformat(str(x).replace('Z','+00:00'))
        return d.astimezone(TZ) if d.tzinfo else None
    except (ValueError,TypeError,OverflowError):
        return None

def anchor(pub):
    a=pub.astimezone(TZ)
    if a.time()>=time(17,30):
        a=(a+timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0)
    while a.weekday()>=5:
        a=(a+timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0)
    if a.time()<time(9):
        a=a.replace(hour=9,minute=0,second=0,microsecond=0)
    return a

def traded(b):
    return (stamp(b.get('t')) and all(num(b.get(k)) for k in ('open','high','low','close','volume'))
            and b['volume']>0 and 0<b['low']<=min(b['open'],b['close'])<=max(b['open'],b['close'])<=b['high'])

def movement(bars,reference,sign):
    if not bars or not num(reference) or reference<=0:return None
    fav=max((100*sign*((b['high'] if sign>0 else b['low'])/reference-1),b['t']) for b in bars)[0]
    adverse=min(100*sign*((b['low'] if sign>0 else b['high'])/reference-1) for b in bars)
    close=100*sign*(bars[-1]['close']/reference-1)
    peak=next(b['t'] for b in bars if abs(100*sign*((b['high'] if sign>0 else b['low'])/reference-1)-fav)<1e-8)
    up=next((b['t'] for b in bars if 100*sign*((b['high'] if sign>0 else b['low'])/reference-1)>=2),None)
    down=next((b['t'] for b in bars if 100*sign*((b['low'] if sign>0 else b['high'])/reference-1)<=-2),None)
    return dict(favorable=max(0,fav),adverse=max(0,-adverse),close=close,peak=peak,
        sustained=fav>=2 and close>=2 and close>=fav/2,
        hit_first=bool(up and (not down or up<down)),ambiguous=bool(up and down and up==down))

def build_case(event,bars,now,interval=1):
    """Completed day, actual trades only; no partial-session label or invented data."""
    pub=stamp(event.get('pub') or event.get('published'))
    direction=event.get('direction'); sign=1 if direction=='Positiv' else -1
    if not pub or direction not in ('Positiv','Negativ') or not num(event.get('score')):return None
    a=anchor(pub); dayend=datetime.combine(a.date(),time(17,30),TZ)
    available=dayend+timedelta(minutes=30)
    if now.astimezone(TZ)<available:return None
    # If release was inside a bar, exclude that bar from post-publication data.
    bs=[]
    for b in bars:
        if traded(b):
            bs.append(dict(b,t=stamp(b['t'])))
    bs=sorted({b['t']:b for b in bs}.values(),key=lambda b:b['t'])
    prev=[b for b in bs if b['t']+timedelta(minutes=interval)<=a and time(9)<=b['t'].time()<time(17,30)]
    post=[b for b in bs if b['t'].date()==a.date() and b['t']>=a and b['t']<dayend]
    pre=a!=pub
    if not prev or len(post)<3 or dayend-post[-1]['t']>timedelta(minutes=45):return None
    if not pre and a-prev[-1]['t']>timedelta(minutes=10):return None
    if not pre and post[0]['t']-a>timedelta(minutes=10):return None
    if pre:
        prior=a.date()-timedelta(days=1)
        while prior.weekday()>=5:prior-=timedelta(days=1)
        if prev[-1]['t'].date()!=prior or prev[-1]['t'].time()<time(16,45):return None
    baseline=prev[-1]['close']
    total=movement(post,baseline,sign)
    if not total:return None
    peak=total.pop('peak')
    total['peak_minutes']=int((peak-a).total_seconds()/60) if total['favorable']>0 else None
    checkpoints=[]
    extra=[]
    for minute in sorted(set(SLOTS).union(range(30,510,15))):
        target=a+timedelta(minutes=minute)
        early=[b for b in post if b['t']+timedelta(minutes=interval)<=target]
        late=[b for b in post if b['t']>=target]
        if not early or not late or target-(early[-1]['t']+timedelta(minutes=interval))>timedelta(minutes=5):continue
        if late[0]['t']-target>timedelta(minutes=5):continue
        price=early[-1]['close']
        rest=movement(late,price,sign)
        rest.pop('peak')
        rest['elapsed']=minute;rest['reaction']=100*sign*(price/baseline-1)
        (checkpoints if minute in SLOTS else extra).append(rest)
    # Traded minute closes from the same reference. No forward filling over gaps.
    from math import ceil
    minutes66=[[ceil((b['t']-a).total_seconds()/60+interval),round(100*sign*(b['close']/baseline-1),5)]
               for b in post if interval==1 and b['t']+timedelta(minutes=interval)<=dayend]
    return dict(minutes66=minutes66,size66=event.get('size66'),company=event.get('company'),segment=event.get('segment'),ticker=event.get('ticker'),
        score=event['score'],direction=direction,kind=event.get('kind'),published=pub.isoformat(),
        anchor=a.isoformat(),available_at=available.isoformat(),phase='pre' if pre else 'intraday',
        total=total,checkpoints=checkpoints,day65=extra,interval=interval,source=event.get('source','reconstructed'))

def family(kind):
    # Reuse the current 5.x families, but remain usable independently in tests.
    try:
        from forecast_reference_v54 import family as shared_family
        return shared_family(kind)
    except Exception:
        return kind

@lru_cache(maxsize=1)
def inputs():
    try:cases=json.loads(HISTORY.read_text(encoding='utf-8')).get('cases',[])
    except (ValueError,OSError,AttributeError):cases=[]
    try:
        from news_scanner import load_config
        config=load_config()
    except (ValueError,OSError):config={}
    segments={c['name']:('OMXS30' if c.get('omxs30') else c.get('segment')) for c in config.get('companies',[]) if c.get('name') and c.get('segment_verified')}
    return cases,segments

def target(item,now,segments):
    p=stamp(item.get('published')); direction=item.get('direction')
    if not p or p>now or item.get('publication_precision')!='exact' or direction not in ('Positiv','Negativ') or not num(item.get('news_score')):return None
    a=anchor(p);segment='OMXS30' if item.get('omxs30') else segments.get(item.get('company')) or item.get('segment')
    if segment not in SEGMENTS:segment=None
    return dict(company=item.get('company'),segment=segment,score=item['news_score'],direction=direction,
                kind=item.get('news_type'),pub=p,anchor=a,phase='pre' if a!=p else 'intraday')

def weight(t,c):
    # Segment and session measured, not a hard-coded return multiplier.
    w=math.exp(-abs(t['score']-c['score'])/20)
    if t['segment'] and c.get('segment')!=t['segment']:w*=.35
    if t.get('kind') and c.get('kind') and family(t['kind'])!=family(c['kind']):w*=.65
    if c.get('company')==t['company']:w*=1.3
    return w

def choose(t,cases,obs=None):
    pool=[];seen=set()
    for c in sorted(cases,key=lambda x:str(x.get('published',''))):
        p=stamp(c.get('published')); end=stamp(c.get('available_at'))
        if not p or not end or not p<end<t['pub'] or c.get('direction')!=t['direction'] or c.get('phase')!=t['phase'] or not num(c.get('score')):continue
        # Same company/session: one independent outcome, never count translations twice.
        a=stamp(c.get('anchor')); key=(c.get('company'),a.date() if a else p.date())
        if key in seen:continue
        total=c.get('total') or {}; y=total
        if obs:
            # One nearest time slice per event. No future checkpoint beyond tolerance.
            tol=max(3,min(15,obs['elapsed']*.25))
            candidates=[s for s in c.get('checkpoints',[]) if num(s.get('elapsed')) and num(s.get('reaction')) and abs(s['elapsed']-obs['elapsed'])<=tol]
            if not candidates:continue
            y=min(candidates,key=lambda s:abs(s['elapsed']-obs['elapsed']))
            if abs(y['reaction']-obs['reaction'])>10:continue
        if not all(num(y.get(k)) for k in ('favorable','adverse','close')):continue
        seen.add(key)
        w=weight(t,c)
        if obs:w*=math.exp(-abs(y['reaction']-obs['reaction'])/4-abs(y['elapsed']-obs['elapsed'])/max(5,tol))
        pool.append((c,y,w))
    # Prefer same segment when independently supported; otherwise pooled with explicit fallback.
    same=[x for x in pool if t['segment'] and x[0].get('segment')==t['segment']]
    def sufficient(a):
        if len(a)<MIN_CASES or len({x[0]['company'] for x in a})<MIN_COMPANIES:return False
        return sum(x[2] for x in a)**2/sum(x[2]**2 for x in a)>=MIN_EFFECTIVE
    if sufficient(same):return same,'Samma segment'
    if t['segment'] in ('Large Cap','OMXS30'):
        large=[x for x in pool if x[0].get('segment') in ('Large Cap','OMXS30')]
        if sufficient(large):return large,'Bred storbolagsreferens'
        return [],'Otillräcklig poängsatt storbolagshistorik'
    if sufficient(pool):return pool,'Segmentviktad bred referens'
    return [],'Otillräckligt historiskt underlag'

def quantile(values,q):
    a=sorted(values); threshold=sum(w for _,w in a)*q; sofar=0
    for v,w in a:
        sofar+=w
        if sofar>=threshold:return v
    return a[-1][0]

def summarize(t,pool,scope,obs=None):
    if not pool:return None
    sign=1 if t['direction']=='Positiv' else -1
    den=sum(w for _,_,w in pool)
    eff=den**2/sum(w*w for _,_,w in pool)
    def q(k,p):return quantile([(y[k],w) for _,y,w in pool],p)
    def share(k):
        a=[(y[k],w) for _,y,w in pool if isinstance(y.get(k),bool)]
        return sum(w for v,w in a if v)/sum(w for _,w in a) if a else None
    peaks=[(y['peak_minutes'],w) for _,y,w in pool if num(y.get('peak_minutes'))]
    peak=quantile(peaks,.5) if peaks and not obs else None
    low,high=q('favorable',.1),q('favorable',.9)
    f=q('favorable',.5)
    return dict(potential=sign*f,range=sorted([sign*low,sign*high]),adverse=-sign*q('adverse',.5),adverse_p90=-sign*q('adverse',.9),
        expected_close=sign*q('close',.5),sustained_rate=share('sustained'),
        hit_first_rate=share('hit_first'),peak_minutes=peak,
        n=len(pool),effective_n=round(eff,1),same_segment_n=sum(c.get('segment')==t['segment'] for c,_,_ in pool),
        profile=('Snabb reaktion' if peak<30 else 'Gradvis reaktion' if peak<120 else 'Sen reaktion') if peak is not None else None,
        scope=scope,quality='Litet underlag' if eff<12 else 'Preliminärt modellunderlag')

def observation(t,obs,now):
    if not obs or obs.get('status')!='OK' or obs.get('baseline_type')!='publication' or not num(obs.get('change_pct')) or not num(obs.get('close')) or obs['close']<=0:return None
    end,checked=stamp(obs.get('bar_end')),stamp(obs.get('checked_at'))
    if not end or not checked or not t['anchor']<end<=checked<=now:return None
    if end.date()!=t['anchor'].date() or end.time()>time(17,30) or now-end>timedelta(minutes=MAX_QUOTE_AGE) or checked-end>timedelta(minutes=MAX_QUOTE_AGE):return None
    elapsed=(end-t['anchor']).total_seconds()/60
    if elapsed<=0:return None
    return dict(elapsed=elapsed,reaction=obs['change_pct']*(1 if t['direction']=='Positiv' else -1),quote_asof=end.isoformat())

def forecast(item,now,obs=None,data=None,retrospective=False):
    cases,segments=inputs() if data is None else data
    t=target(item,now,segments)
    high_risk=bool((item.get('risk_v49') or {}).get('forecast_hold'))
    result=dict(version='5.7',at=now.isoformat(),direction=item.get('direction'),status='Ingen entydig riktning eller nyhetstid',retrospective=retrospective,total=None,remaining=None,risk_reference=high_risk)
    if not t:return result
    result.update(segment=t['segment'],phase=t['phase'],anchor=t['anchor'].isoformat(),status='Otillräckligt historiskt underlag')
    pool,scope=choose(t,cases)
    result['total']=summarize(t,pool,scope)
    if high_risk:
        result['status']='Hög risk – endast historisk referens, ej validerad prognos' if result['total'] else 'Hög risk – otillräckligt historiskt underlag'
        result['remaining_status']='Avstår från aktuell kvarvarande potential – hög risk'
        return result
    if result['total']:result['status']='Historisk modelluppskattning · ej livevaliderad'
    sample=observation(t,obs,now)
    result['remaining_status']='Inväntar aktuell verifierad kursobservation'
    if sample:
        pool,scope=choose(t,cases,sample)
        result['remaining']=summarize(t,pool,scope,sample)
        result['quote_asof']=sample['quote_asof'];result['elapsed']=sample['elapsed']
        result['remaining_status']='Baserat på observerad kurs, inte livekurs' if result['remaining'] else 'För lite jämförbar tid-/kursreaktionshistorik'
    elif obs:result['remaining_status']='Kursunderlag för gammalt eller ej jämförbart'
    return result

def view(item,now,obs=None):
    """Shared app/Telegram contract, with stale-price guard on every rendering."""
    high_risk=bool((item.get('risk_v49') or {}).get('forecast_hold'))
    obj=item.get('reaction_v57') or {}
    if obj.get('version')!='5.7' or obj.get('direction')!=item.get('direction') or bool(obj.get('risk_reference'))!=high_risk:
        obj=forecast(item,now,retrospective=True)
    obj=dict(obj)
    if high_risk:
        daily=((item.get('market_context') or {}).get('research') or {}).get('daily_risk') or {}
        obj['risk_atr_pct']=daily.get('atr14_pct') if num(daily.get('atr14_pct')) else None
        # Never turn descriptive historical data into an actionable residual estimate.
        obj['remaining']=None
        obj['remaining_status']='Avstår från aktuell kvarvarande potential – hög risk'
        return obj
    update=item.get('reaction_update_v57') or {}
    if update.get('version')=='5.7' and update.get('direction')==item.get('direction'):
        obj.update({k:update[k] for k in ('remaining','remaining_status','quote_asof','elapsed') if k in update})
    quote=stamp(obj.get('quote_asof'))
    if not quote or not timedelta(0)<=now-quote<=timedelta(minutes=MAX_QUOTE_AGE):
        obj['remaining']=None
        if quote:obj['remaining_status']='Kursunderlag för gammalt – ingen aktuell kvarvarande potential'
    if obs and obj.get('remaining') and stamp(obs.get('bar_end')) and stamp(obs['bar_end'])!=quote:
        obj['remaining']=None;obj['remaining_status']='Ny kursobservation – inväntar omräkning'
    return obj

def backfill_existing(state,now,latest=None):
    for e in state.values():
        if e.get('superseded_by'):continue
        item=e.get('item') or {}
        p=stamp(item.get('published'))
        if not p or not timedelta(0)<=now-p<=timedelta(days=2):continue
        if not item.get('reaction_v57') or item['reaction_v57'].get('direction')!=item.get('direction'):
            item['reaction_v57']=forecast(item,now,retrospective=True)
        obs=latest(e) if latest else None
        if obs and obs.get('bar_end')!=(item.get('reaction_update_v57') or {}).get('quote_asof'):
            item['reaction_update_v57']=forecast(item,now,obs,retrospective=True)
