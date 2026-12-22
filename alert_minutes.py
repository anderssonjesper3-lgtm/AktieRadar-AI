"""Retrospective minute checkpoints only. Never used for scoring or sending."""
from datetime import timedelta
from forecast_v59 import stamp,symbol
from entry_v61 import session

MIN=timedelta(minutes=1)

def trace(pub,sent,bars):
    start=sent.replace(second=0,microsecond=0)
    by_time={b['t']:b for b in bars if session(b['t']) and b['t'].date()==pub.date()
             and b['volume']>0 and b['t']+MIN<=start+2*MIN}
    prior=[t for t in by_time if pub-6*MIN<=t and t+MIN<=pub]
    if not prior:return {}
    t=max(prior)
    return {k:dict(end=(u+MIN).isoformat(),price=by_time[u]['close'],high=by_time[u]['high'])
            for k,u in [('before',t),('complete',start-MIN),('during',start),('next',start+MIN)]
            if u in by_time}

def collect(state,now):
    from news_followup import quotes
    from learn_v59 import bars_for
    for e in state.values():
        if e.get('superseded_by') or e.get('alert_minutes'):continue
        i=e.get('item') or {}
        sent=stamp(e.get('pre_alert_sent') or e.get('directional_alert_sent'))
        pub=stamp(i.get('published'))
        if not sent or not pub or not session(pub) or not pub<=sent or not 20*MIN<=now-sent<=180*MIN:continue
        if not symbol(i) or i.get('publication_precision')!='exact':continue
        if e.get('minute_attempts',0)>=3:continue
        e['minute_attempts']=e.get('minute_attempts',0)+1
        try:
            path=trace(pub,sent,bars_for(quotes(symbol(i),'1m')))
            if len(path)>1:e['alert_minutes']=path
        except Exception as exc:print('Minute check unavailable',type(exc).__name__)
        break
