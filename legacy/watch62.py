from datetime import timedelta
from news_monitor import fresh_for_alert, news_event_key

def extra_watch(item,entry,now,seen):
    # This route relaxes only small-company score and persistence filters.
    if not (item.get('radar62') or {}).get('live') or not entry:return False
    if any(entry.get(k) for k in ('superseded_by','directional_alert_sent','pre_alert_sent','momentum_update_sent')):return False
    if not fresh_for_alert(item,now,45) or item.get('publication_precision')!='exact':return False
    from forecast_v59 import stamp
    first=stamp(entry.get('first_seen'))
    if not first or not timedelta(0)<=now-first<=timedelta(minutes=45):return False
    key=news_event_key(item)
    return 'yellow:'+key not in seen and 'direction:'+key not in seen

