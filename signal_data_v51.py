"""Read-only selection of confirmed Telegram events; no analysis or alert changes."""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from potential_v48 import stamp
from news_presentation import compact_view

TZ=ZoneInfo('Europe/Stockholm')
SEND_FIELDS=(('pre_alert_sent','pre_alert_snapshot'),('directional_alert_sent','alert_snapshot'),('momentum_update_sent','momentum_update_snapshot'))

def sends(entry,now):
    values=[]
    for field,snapfield in SEND_FIELDS:
        snap=entry.get(snapfield) or {}
        t=stamp(snap.get('sent_at')) or stamp(entry.get(field))
        if t and t<=now:values.append((t,snap))
    return sorted(values,key=lambda pair:pair[0])

def signal_rows(state,now=None,hours=24):
    now=now or datetime.now(timezone.utc)
    grouped={}
    # Resolve superseded IDs to the canonical production event, preserving sent evidence.
    for key,entry in state.items():
        seen=set(); target=key
        while target in state and state[target].get('superseded_by') and target not in seen:
            seen.add(target);target=state[target]['superseded_by']
        if target not in state or target in seen:continue
        canonical=state[target]
        identity=(canonical.get('item') or {}).get('event_key') or target
        group=grouped.setdefault(identity,{'entry':canonical,'sends':{}})
        if sends(canonical,now) and not sends(group['entry'],now):group['entry']=canonical
        for t,snap in sends(entry,now):
            old=group['sends'].get(t)
            if not old or (snap.get('text') and not old.get('text')):group['sends'][t]=snap
    rows=[]
    for g in grouped.values():
        sent=sorted(g['sends'].items())
        if not sent or not any(now-t<timedelta(hours=hours) for t,_ in sent):continue
        e=g['entry'];item=e.get('item') or {}
        if not item:continue
        rows.append(dict(item=item,entry=e,first_sent=sent[0][0],latest_sent=sent[-1][0],sends=sent))
    return sorted(rows,key=lambda r:r['first_sent'],reverse=True)

def scan_status(events,now):
    candidates=[]
    for e in events:
        if e.get('event')!='scan_finished':continue
        t=stamp(e.get('scan_started'))
        try:
            if t:
                end=t+timedelta(seconds=float(e.get('seconds',0)))
                if end<=now:candidates.append(end)
        except (ValueError,TypeError,OverflowError):continue
    return max(candidates) if candidates else None

def observed(entry,now):
    valid=[]
    for o in (entry.get('observations') or {}).values():
        t=stamp(o.get('bar_end'))
        if o.get('status')=='OK' and t and t<=now:valid.append((t,o))
    return max(valid,key=lambda x:x[0])[1] if valid else None

def panel_view(row,now):
    item=dict(row['item'])
    # Show the direction and original news score actually communicated in the first
    # alert, without presenting the old forecast as current.
    sent_view=row['sends'][0][1].get('view') or {}
    v=compact_view(item,observed(row['entry'],now),now=now)
    from radar_v64 import sent_decision
    radar=sent_decision(sent_view)
    v['radar64']=radar
    v['sent_score']=radar.get('score',sent_view.get('score'))
    if radar:
        v.update(score=radar['score'],signal=radar['route'],radar64=radar)
    v['sent_side']=sent_view.get('side')
    v['sent_mode']=row['sends'][0][1].get('mode')
    return v
