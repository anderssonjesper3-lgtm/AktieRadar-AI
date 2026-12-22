"""Retrospective minute checkpoints only. Never used for scoring or sending."""
from datetime import timedelta
from forecast_v59 import stamp,symbol
from entry_v61 import session

MIN=timedelta(minutes=1)

def trace(pub,sent,bars):
    start=sent.replace(second=0,microsecond=0)
    by_time={b['t']:b for b in bars if session(b['t']) and b['t'].date()==pub.date()
             and b['volume']>0 and b['t']+MIN<=start+2*MIN}
    prior=[t for t in by_time if pub-21*MIN<=t and t+MIN<=pub]
    t=max(prior,default=None)
    return {k:dict(end=(u+MIN).isoformat(),opening=by_time[u].get('open'),price=by_time[u]['close'],high=by_time[u]['high'])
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
        if e.get('minute_attempts_v2',0)>=3:continue
        e['minute_attempts_v2']=e.get('minute_attempts_v2',0)+1
        try:
            bars=bars_for(quotes(symbol(i),'1m'))
            path=trace(pub,sent,bars)
            e['minute_info']={'bars':len(bars),'checkpoints':len(path)}
            if any(k!='before' for k in path):e['alert_minutes']=path
        except Exception as exc:print('Minute check unavailable',type(exc).__name__)
        break
