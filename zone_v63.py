"""Experimental, long-only price ranges frozen when the first alert is sent."""
from datetime import datetime, time, timedelta
from statistics import median
from math import ceil, floor
from forecast_v59 import anchor, stamp, num, symbol, read, TZ, quantile
from segment_v58 import label, category
from guard_v62 import blocked, limited
from entry_v61 import session

WINDOW = 30
COST = 0.30  # percentage points, scenario for spread + fees, not broker-specific
MIN = timedelta(minutes=1)


MISSING_RISK = 'Riskunderlag saknas'


def excluded(item):
    risk = item.get('risk_v49') or {}
    first = (item.get('forecast_v59') or {}).get('first60') or {}
    if blocked(item) or item.get('direction') != 'Positiv':
        return 'Ingen lång zon'
    if risk.get('forecast_hold') or first.get('hold') or (item.get('reaction_v57') or {}).get('risk_reference'):
        return 'Riskspärr'
    if risk.get('level') in (None, 'Otillräckligt underlag'):
        return MISSING_RISK
    if risk.get('level') not in ('Låg identifierad', 'Förhöjd'):
        return 'Risk ej godkänd'
    if limited(item):
        return 'Låg prioritet'
    if item.get('article_status')!='ok' or not item.get('segment_verified'):
        return 'Underlag saknas'
    return ''


def ref_before(pub, bars, interval=1, *, max_age=5):
    """Only completed, traded bars. Never use a partial release bar."""
    start = anchor(pub)
    prior = start.date()-timedelta(days=1)
    while prior.weekday()>4:
        prior -= timedelta(days=1)
    for b in sorted(bars, key=lambda x:x['t'], reverse=True):
        t = stamp(b['t'])
        if not t or not session(t) or not num(b.get('close')) or b['close']<=0 or not b.get('volume',0)>0:
            continue
        end = t+interval*MIN
        if end>pub:
            continue
        if start>pub or start.time()==time(9):
            if t.date()!=prior or end.time()<time(17,15):
                continue
        elif t.date()!=pub.date() or pub-end>max_age*MIN:
            continue
        return dict(ref=round(b['close'],6),ref_at=end.isoformat())
    return {}


def previous_close(pub, ticker):
    from market_context import load_cache
    prior=anchor(pub).date()-timedelta(days=1)
    while prior.weekday()>4:
        prior-=timedelta(days=1)
    if prior>=pub.date():return {}
    prices=load_cache().get('prices',{})
    for k in (ticker,ticker.removesuffix('.ST'),ticker.removesuffix('.ST').replace('-',' ')):
        for day,p in reversed(prices.get(k,[])):
            if day==prior.isoformat() and num(p) and p>0:
                return dict(ref=p,ref_at=day,daily=True)
    return {}


def history(pub):
    archive=read('reaction_history_v57.json')
    generated=stamp(archive.get('generated_at'))
    data=archive.get('cases',[]) if generated and generated<pub else []
    return data+[c['path63'] for c in read('forecast_cases_v59.json').get('cases',[]) if c.get('path63')]


def profile(item, pub, now, cases):
    a=anchor(pub)
    phase='pre' if a>pub else 'intraday'
    ticker=symbol(item)
    seg=label(item)
    group=category(item)
    unique={}
    for c in cases:
        available=stamp(c.get('available_at'))
        day=stamp(c.get('anchor'))
        sym=c.get('ticker')
        if not (sym and day and available and day<available<pub and day.date()<a.date()
                and c.get('phase')==phase and c.get('direction')=='Positiv'
                and num(c.get('score')) and num((c.get('total') or {}).get('favorable'))):
            continue
        same=bool(c.get('kind')) and category({'news_type':c['kind']})==group
        peer=c.get('segment')==seg or {seg,c.get('segment')}=={'Large Cap','OMXS30'}
        if sym!=ticker and not peer:continue
        distance=abs(c['score']-item['news_score'])
        if distance>30:continue
        key=(sym,day.date())
        rank=(same,-distance,-c.get('interval',5))
        if key not in unique or rank>unique[key][0]:
            unique[key]=(rank,c)
    rows=[(c,r[0]) for r,c in unique.values()]
    own=[c for c,same in rows if c['ticker']==ticker and same]
    similar=[c for c,same in rows if same]
    pool=[c for c,_ in rows]
    def enough(samples,n):
        return len(samples)>=n and len({c['ticker'] for c in samples})>=3
    personal={'own_n':len(own)}
    if own:
        peaks=[c['total']['peak_minutes'] for c in own if num(c['total'].get('peak_minutes'))]
        personal.update(own_peak=median(c['total']['favorable'] for c in own),
                        own_time=median(peaks) if peaks else None)
    if len(own)>=6:pool,scope=own,'Bolaget'
    elif enough(similar,8):pool,scope=similar,'Liknande nyheter'
    elif enough(pool,10):scope='Segment, blandade nyheter'
    else:return dict(personal,reason='För lite historik',n=len(pool),own=len(own))
    pulls=[c for c in pool if num(c.get('pullback'))]
    info=dict(personal,scope=scope,n=len(pool),own=len(own))
    if len(pulls)>=5:
        info.update(pullback=median(c['pullback'] for c in pulls),
                    recovered=sum(c['recovered'] for c in pulls)/len(pulls))
    # Compare complete observed checkpoints, avoiding selection on future highs.
    choices=[]
    for wait in (5,10,15,20,30):
        if a+wait*MIN<now or (a+wait*MIN).time()>=time(17,30):continue
        sample=[]
        for c in pool:
            p=next((x for x in c.get('checkpoints',[]) if x.get('elapsed')==wait),None)
            if p and all(num(p.get(k)) for k in ('reaction','adverse','close','favorable')):
                sample.append((c,p))
        if len(sample)<max(6,ceil(.7*len(pool))):continue
        if scope!='Bolaget' and len({c['ticker'] for c,p in sample})<3:continue
        # Same issuer gains weight as observations accumulate, without
        # counting a weighted observation as another independent event.
        def mid(k):
            return quantile([(p[k],2 if c in own else 1) for c,p in sample],.5)
        net=mid('close')-COST
        risk=mid('adverse')
        if net<=0:continue
        choices.append((net-.5*risk,-wait,sample))
    if not choices:return dict(info,reason='Inget tydligt intervall')
    utility,negwait,sample=max(choices,key=lambda x:x[:2])
    if utility<=0:return dict(info,reason='Svag historik efter kostnad')
    def level(fn,q=.5):
        return quantile([(fn(p),2 if c in own else 1) for c,p in sample],q)
    low=level(lambda p:p['reaction'],.25)
    peak=level(lambda p:(100+p['reaction'])*(1+p['favorable']/100))/100
    final=level(lambda p:(100+p['reaction'])*(1+p['close']/100))/100
    # Upper bound leaves room to historical close net of assumed round trip.
    high=min(level(lambda p:p['reaction'],.75),100*(final/(1+COST/100)-1))
    if not -100<low<high or peak<=1 or high>=100*(peak-1):
        return dict(info,reason='Ingen marginal')
    peaks=[c['total']['peak_minutes'] for c,p in sample if num(c['total'].get('peak_minutes'))]
    return dict(info,n=len(sample),own=sum(c['ticker']==ticker and c in own for c,p in sample),
                wait=-negwait,low_pct=low,high_pct=high,peak_pct=100*(peak-1),
                peak_minutes=median(peaks) if peaks else None,
                adverse=median(p['adverse'] for c,p in sample),
                recovery=sum(p['close']>0 for c,p in sample)/len(sample))


def bind(z, ref):
    if not num(ref) or ref<=0 or not num(z.get('low_pct')):return z
    digits=2 if ref>=10 else 4 if ref>=.1 else 6
    factor=10**digits
    lo=ceil(ref*(1+z['low_pct']/100)*factor-1e-8)/factor
    hi=floor(ref*(1+z['high_pct']/100)*factor+1e-8)/factor
    target=round(ref*(1+z['peak_pct']/100),digits)
    if not 0<lo<hi<target:return dict(z,reason='För smalt intervall')
    return dict(z,ref=ref,low=lo,high=hi,target=target,reason='')


def build(item, now, cases=None, reference=None):
    now=stamp(now)
    pub=stamp(item.get('published'))
    z=dict(version='6.3',at=now.isoformat(),cost=COST)
    reason=excluded(item)
    if reason:
        # A timestamped reference can still be shown without modelling an entry.
        z['reason']=reason
        if (reason==MISSING_RISK and pub and pub<=now<anchor(pub)+WINDOW*MIN
                and item.get('publication_precision')=='exact' and symbol(item)):
            z['ticker']=symbol(item)
        return z
    if not pub or pub>now or item.get('publication_precision')!='exact' or not symbol(item) or not num(item.get('news_score')):
        return dict(z,reason='Osäker referens')
    a=anchor(pub)
    end=min(a+WINDOW*MIN,a.replace(hour=17,minute=30,second=0,microsecond=0))
    if now>=end:return dict(z,reason='Tidsfönster stängt')
    z.update(ticker=symbol(item),start=a.isoformat(),end=end.isoformat())
    z.update(profile(item,pub,now,history(pub) if cases is None else cases))
    if reference:
        asof=stamp(reference.get('ref_at'))
        if reference.get('daily') or (asof and asof<=pub and (a>pub or pub-asof<=5*MIN)):
            z.update(reference)
    if not z.get('wait'):return z
    z['end']=min(end,a+(z['wait']+5)*MIN).isoformat()
    z['begin']=(a+max(0,z['wait']-5)*MIN).isoformat()
    if not z.get('ref'):return dict(z,reason='Referens saknas')
    return bind(z,z['ref'])


def attach(item):
    """Bound quote wait. A missing quote must never cancel an alert."""
    try:
        now=datetime.now(TZ)
        z=build(item,now)
        item['zone63']=z
        pub=stamp(item.get('published'))
        ticker=symbol(item)
        if not ticker or not pub or pub>now or item.get('publication_precision')!='exact':return
        # The display quote is independent of entry eligibility and manual inputs.
        z['quote_before']={}
        ref=previous_close(pub,ticker) if anchor(pub)>pub or pub.time()==time(9) else {}
        if not ref:
            from threading import Thread
            from queue import Queue
            queue=Queue()
            def load():
                try:
                    from news_followup import quotes
                    from learn_v59 import bars_for
                    result=ref_before(pub,bars_for(quotes(ticker,'5m')),5,max_age=20)
                except Exception:result={}
                queue.put(result)
            Thread(target=load,daemon=True).start()
            ref=queue.get(timeout=1.5)
        if ref:
            z['quote_before']=ref
            # Keep the same five-minute cutoff as the training data.
            if z.get('ticker') and (ref.get('daily') or anchor(pub)>pub or pub.time()==time(9)
                                    or pub-stamp(ref['ref_at'])<=5*MIN):
                item['zone63']=bind(dict(z,**ref),ref['ref'])
            elif z.get('wait'):
                z['reason']='För gammal referenskurs'
    except Exception as exc:
        item.setdefault('zone63',dict(reason='Underlag saknas'))
        print('6.3',type(exc).__name__)


def active(z,now):
    start,end=stamp(z.get('begin')),stamp(z.get('end'))
    return start and end and start<=stamp(now)<end


def compare(z,ask,now):
    if not z.get('high') or not active(z,now) or not num(ask) or ask<=0:return None
    status='Under zonen' if ask<z['low'] else 'Över zonen' if ask>z['high'] else 'Inom zonen'
    return status,100*(z['target']/ask-1)


def window(z):
    return '–'.join(stamp(z[k]).strftime('%H:%M') for k in ('begin','end'))


def zone_line(z):
    from news_presentation import price
    if not z.get('high'):return z.get('reason') or '–'
    return price(z['low']).removesuffix(' kr')+'–'+price(z['high'])


def training_path(case,bars,now):
    """Reuse the nightly bars. Never use a revised case prior to collection."""
    from reaction_v57 import build_case
    pub=stamp(case.get('published'))
    if case.get('direction')!='Positiv' or not pub or not ref_before(pub,bars,5):return None
    if not stamp(case.get('signal_at')) or stamp(case['signal_at'])>anchor(pub)+WINDOW*MIN:return None
    c=build_case(case,bars,now,interval=5)
    if not c:return None
    c['available_at']=now.isoformat()
    c['checkpoints']=[p for p in c['checkpoints'] if p['elapsed'] in (5,10,15,20,30)
                      and anchor(pub)+p['elapsed']*MIN>=stamp(case['signal_at'])]
    a=anchor(pub)
    seq=[b['close'] for b in bars if a<=b['t']<a+30*MIN]
    if len(seq)>=3:
        high=seq[0]
        worst=0
        for i,p in enumerate(seq):
            high=max(high,p)
            draw=100*(1-p/high)
            if draw>worst:
                worst=draw
                c.update(pullback=draw,recovered=max(seq[i:])>=high)
    return c


def evaluate(z,sent,bars,now):
    """Forward test only. Use a traded minute open, never assume a limit fill."""
    sent=stamp(sent)
    begin,end,issued=(stamp(z.get(k)) for k in ('begin','end','at'))
    if not all((sent,begin,end,issued)) or issued>sent or sent>=end or not z.get('high'):return None
    close=end.replace(hour=17,minute=30,second=0,microsecond=0)
    if stamp(now)<close+30*MIN:return None
    seq=sorted([b for b in bars if max(sent,anchor(sent))<=b['t']<close and b['t'].date()==end.date()
                and session(b['t']) and b.get('volume',0)>0 and b['open']>0],key=lambda b:b['t'])
    if not seq or close-seq[-1]['t']>5*MIN or seq[0]['t']-anchor(sent)>2*MIN:return None
    span=[b for b in seq if begin<=b['t']<end]
    if not span:return None
    cost=z['cost']
    def net(p):return round(100*(seq[-1]['close']/p-1)-cost,4)
    result=dict(direct=net(seq[0]['open']),entered=False,target_seen=any(b['high']>=z['target'] for b in seq))
    fill=next((b for b in span if z['low']<=b['open']<=z['high']),None)
    if fill:
        post=[b for b in seq if b['t']>=fill['t']]
        p=fill['open']
        result.update(entered=True,price=p,when=fill['t'].isoformat(),net=net(p),
                      worst=round(100*(min(b['low'] for b in post)/p-1),4),
                      hit=any(b['high']>=z['target'] for b in post))
    return result


def audit(state,old,now,fetch):
    saved=dict(old)
    def first(e):
        stamps=[stamp((e.get(k) or {}).get('sent_at')) for k in ('pre_alert_snapshot','alert_snapshot')]
        return min((s for s in stamps if s),default=stamp(now))
    for entry in sorted(state.values(),key=first):
        if entry.get('superseded_by'):continue
        item=entry.get('item') or {}
        snaps=[entry[k] for k in ('pre_alert_snapshot','alert_snapshot') if stamp((entry.get(k) or {}).get('sent_at'))]
        if not snaps:continue
        snap=min(snaps,key=lambda x:stamp(x['sent_at']))
        z=(snap.get('view') or {}).get('zone63') or {}
        sent=stamp(snap['sent_at'])
        ticker=z.get('ticker')
        if not ticker or not z.get('high') or not stamp(z.get('end')):continue
        day=stamp(z['end'])
        key=ticker+'|'+day.date().isoformat()
        if key in saved or not day.replace(hour=18,minute=0)<=stamp(now)<day+timedelta(days=7):continue
        try:
            result=evaluate(z,sent,fetch(ticker),now)
            if result:saved[key]=dict(result,company=item.get('company'),sent=sent.isoformat(),zone=z)
        except Exception as exc:print('Zone audit',type(exc).__name__)
    return saved
