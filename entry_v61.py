"""Read-only price repricing and forward-only paper trades from frozen alerts."""
from datetime import timedelta,time
from forecast_v59 import stamp, num, anchor, TZ

MINUTE=timedelta(minutes=1)
WAITS=(1,2,3)

def session(t):
    return t.weekday()<5 and time(9)<=t.time()<time(17,30)

def snapshot(view):
    f=view.get('forecast_v59') or {}
    a=f.get('first60') or {}
    from radar_v64 import sent_decision
    radar=sent_decision(view)
    if radar:
        original=radar.get('entry')
        cost=radar.get('entry_cost')
        if not num(cost):
            cost=max(0,a['priority']-original) if num(a.get('priority')) and num(original) else 0
        a=dict(a,priority=original,entry_cost=cost)
    return f,a

def bar_after(bars,target):
    # Do not use the open of an already started bar or fill across a long halt.
    return next((b for b in bars if target<=b['t']<target+2*MINUTE),None)

def reprice(view,bars,now,*,manual_price=None):
    f,a=snapshot(view)
    original=a.get('priority')
    result={'original':original}
    model=a.get('model') or {}
    t=stamp(a.get('entry_at'))
    now=stamp(now)
    def stop(reason):
        return dict(result,status=reason)
    if a.get('hold') or (view.get('risk_v49') or {}).get('forecast_hold'):
        return stop('Hög risk · ingen omräkning')
    if not t or not num(original) or not all(num(model.get(k)) for k in ('max','close','adverse')):
        return stop('Ingen fryst entréprognos i första Telegram')
    if now<t:return stop('Väntar på modellens entrétid '+t.strftime('%H:%M'))
    if now.date()!=t.date() or not session(now):return stop('Handelsdagen avslutad')
    valid=[b for b in bars if b['t'].date()==t.date() and session(b['t']) and b['t']+MINUTE<=now]
    if not valid:return stop('Väntar på avslutad minut med handel')
    latest=valid[-1]
    end=latest['t']+MINUTE
    age=(now-end).total_seconds()/60
    if manual_price is not None:
        if not num(manual_price) or manual_price<=0:return stop('Ogiltig kurs')
        result.update(price=manual_price,manual=True)
    else:
        result.update(asof=end,age=int(age),price=latest['close'])
    if manual_price is None and age>20:return stop('Kursen är äldre än 20 minuter · poäng pausad')
    base=bar_after(valid,t)
    if not base:return stop('Saknar handlad minut nära modellens entré')
    sign=1 if view.get('side')=='BULL' else -1
    if view.get('side') not in ('BULL','BEAR') or f.get('direction')!=('Positiv' if sign==1 else 'Negativ'):
        return stop('Riktning saknas eller har ändrats')
    price=result['price']
    start=base['open']
    if not num(start) or start<=0:return stop('Ogiltig referenskurs')
    move=sign*100*(price/start-1)
    target_price=start*(1+sign*model['max']/100)
    remaining=max(0,100*sign*(target_price/price-1))
    result.update(base=start,base_at=base['t'],move=sign*move,target=target_price,remaining=sign*remaining)
    if move<=-max(model['adverse'],0.01):
        return stop('Motrörelsen har nått modellens risknivå · poäng pausad')
    # Rebase the original median close and adverse levels. A falling price
    # alone must never promote a BULL candidate. No new historical fit.
    expected=(model['close']-move)*start/price
    risk=max(0,(model['adverse']+move)*start/price)
    score=round(max(0,min(original,50+8*expected+3*remaining-5*risk-a.get("entry_cost",0))))
    if remaining<=1e-8:score=0
    return dict(result,current=score,status='Målnivån nådd' if score==0 and remaining<=1e-8 else 'Omräknad från första prognosen')

def candidates(records):
    # Only the earliest confirmed alert per event can qualify.
    seen=set()
    rows=sorted((r for r in records if not r.get('superseded_by') and stamp((r.get('alert') or {}).get('at'))),
                key=lambda r:stamp(r['alert']['at']))
    for row in rows:
        key=row.get('event_key') or row['id']
        if key in seen:continue
        seen.add(key)
        alert=row['alert']
        f,a=snapshot(alert)
        sent=stamp(alert['at'])
        issued=stamp(f.get('at'))
        if (alert.get('side')!='BULL' or f.get('direction')!='Positiv' or
            not issued or issued>sent or not row.get('ticker') or a.get('hold') or
            not num(a.get('priority')) or a['priority']<=70 or not a.get('model')):continue
        yield key,dict(company=row['company'],ticker=row['ticker'],sent=sent.isoformat(),score=a['priority'])

def simulate(signal,bars,now):
    sent=stamp(signal['sent'])
    day=anchor(sent)
    end=day.replace(hour=17,minute=30,second=0,microsecond=0)
    if now<end+30*MINUTE:return {}
    data=[b for b in bars if b['t'].date()==day.date() and session(b['t'])]
    if not data or data[-1]['t']<end-5*MINUTE:return {}
    results={}
    for wait in WAITS:
        target=max(day,sent+wait*MINUTE)
        first=bar_after(data,target)
        if not first:continue
        post=[b for b in data if b['t']>=first['t']]
        p=first['open']
        def pct(q):return round(100*(q/p-1),4)
        results[str(wait)]=dict(at=first['t'].isoformat(),price=p,exit=data[-1]['close'],
            end=(data[-1]['t']+MINUTE).isoformat(),ret=pct(data[-1]['close']),
            high=pct(max(b['high'] for b in post)),low=pct(min(b['low'] for b in post)))
    return results

def collect(records,old,now,fetch):
    saved={}
    cache={}
    for key,signal in candidates(records):
        previous=old.get(key) or {}
        fills=previous.get('fills',{}) if previous.get('sent')==signal['sent'] else {}
        day=anchor(stamp(signal['sent']))
        status='Uppmätt' if len(fills)==3 else 'Ofullständig minutdata'
        if len(fills)<3:
            if now<day.replace(hour=18,minute=0,second=0,microsecond=0):
                status='Väntar på handelsdagens slut'
            elif now-day>timedelta(days=7):
                status='Minutdata saknas eller är ofullständig'
            else:
                ticker=signal['ticker']
                try:
                    if ticker not in cache:cache[ticker]=fetch(ticker)
                    fills={**simulate(signal,cache[ticker],now),**fills}
                    if len(fills)==3:status='Uppmätt'
                except Exception as exc:
                    status='Kursfel · nytt försök'
                    print('Minute history unavailable',ticker,type(exc).__name__)
        saved[key]=dict(signal,fills=fills,status=status)
    return saved
