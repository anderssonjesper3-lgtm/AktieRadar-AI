"""Supplement confirmed legacy alerts with fresh 6.8 decisions only."""
from datetime import datetime, timezone
from radar_v68 import assess, preview, stamp, MIN
from shadow_v68 import groups, SELECT
from reaction_v57 import inputs
from news_ai_pilot import news_event_key
from news_presentation import decision_view

POLICY='news-first-v68'

def sent(e):
    return any(e.get(k) for k in ('pre_alert_sent','directional_alert_sent','momentum_update_sent'))

def identities(state,now):
    # Include translations, even if the old route selected just one of them.
    aliases={}
    active={k:e for k,e in state.items() if stamp(e.get('first_seen')) and 0<=(now-stamp(e['first_seen']))/MIN<=50}
    for key,group in groups(active,now):
        marker='group68:'+key
        for e in group:
            aliases[id(e)]=marker
    return aliases

def dispatch(state,started,seen,send,persist,record,clock=lambda:datetime.now(timezone.utc)):
    now=clock()
    stats={'active':True,'confirmed':0,'failed':0}
    recent={k:e for k,e in state.items() if stamp(e.get('first_seen')) and
            0<= (now-stamp(e['first_seen']))/MIN <=45}
    for key,g in groups(recent,now):
        if any(sent(e) for e in g):continue
        markers={'group68:'+key}
        for e in g:
            marker=news_event_key(e['item'])
            markers.update(('yellow:'+marker,'direction:'+marker))
        if markers & seen:continue
        # The scanner sets first_seen on insertion. Existing test cards, replays
        # and subsequently observed price spikes must never trigger Telegram.
        if any(stamp(e['first_seen'])<started for e in g):continue
        try:
            c=assess(g,clock(),inputs()[0])
            if c['replay'] or c['route'] not in SELECT or not c['verified']:continue
            if not 0<=(clock()-stamp(c['published']))/MIN<=45:continue
            e=next(x for x in g if x['item']['title']==c['title'])
            item=e['item']
            view=decision_view(item)
            view.update(day66=c['first'],signal68=c,side='BEVAKA' if c['restricted'] else 'BULL',
                        score=c['news'],kind=c['kind'])
            message=preview(c).replace('BEVAKNING', 'BEVAKNING · 6.8', 1) if c['route']=='Explosiv' else preview(c)
            if not c['first']:message+='\nFör få jämförelser för dagsprognos.'
            message=message[:3800]
            send(message)
        except Exception as exc:
            stats['failed']+=1
            print('Telegram 6.8 unconfirmed',type(exc).__name__,flush=True)
            continue
        at=clock().isoformat()
        e['pre_alert_sent']=at
        e['pre_alert_snapshot']=dict(sent_at=at,policy=POLICY,mode=c['route']+' 6.8',
                                     view=view,text=message)
        seen.update(markers)
        persist()
        stats['confirmed']+=1
        record(dict(event='telegram68_confirmed',id=item['id'],confirmed=at,
                    published=c['published'],route=c['route'],movement=c['move']))
    return stats
