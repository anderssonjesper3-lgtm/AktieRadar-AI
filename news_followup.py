import json
from pathlib import Path
from datetime import datetime, timezone, timedelta
import re
import pandas as pd

STATE = Path(__file__).with_name('news_followup_state.json')
SLOTS = (20,35,50,65,80)


def trading_anchor(anchor):
    # Weekday session approximation; never fabricate bars on exchange holidays.
    from zoneinfo import ZoneInfo
    local=anchor.astimezone(ZoneInfo('Europe/Stockholm'))
    if local.hour>17 or (local.hour==17 and local.minute>=30):local+=timedelta(days=1);local=local.replace(hour=9,minute=0,second=0,microsecond=0)
    while local.weekday()>=5:local=(local+timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0)
    if local.hour<9:local=local.replace(hour=9,minute=0,second=0,microsecond=0)
    return local.astimezone(timezone.utc)

def stamp(value):
    return datetime.fromisoformat(str(value)).astimezone(timezone.utc)

def load_state(path=STATE):
    return json.loads(path.read_text()) if path.exists() else {}

def quotes(ticker, interval):
    import yfinance as yf
    return yf.Ticker(ticker).history(period='5d', interval=interval, auto_adjust=False, timeout=10)

def observe(frame, published, now, minutes, target=None):
    if frame.empty or frame.index.tz is None:
        return {'status':'Kursdata saknas'}
    frame = frame.sort_index().dropna(subset=['Close','Volume'])
    ends = frame.index + pd.Timedelta(minutes=minutes)
    cutoff = min(now, target) if target is not None else now
    frame = frame.loc[ends <= cutoff]
    ends = frame.index + pd.Timedelta(minutes=minutes)
    before = frame.loc[ends <= published]
    after = frame.loc[frame.index >= published]
    if before.empty or after.empty:
        return {'status':'Väntar på stapel efter nyheten'}
    end = after.index[-1] + pd.Timedelta(minutes=minutes)
    age = (cutoff-end).total_seconds()/60
    if age > (minutes if target is not None else 40):
        return {'status':'För gammal kursdata','age_minutes':round(age,1)}
    close = frame.Close
    baseline = float(before.Close.iloc[-1])
    normal = float(before.Volume.tail(20).mean())
    if baseline <= 0 or normal <= 0 or len(close)<21:
        return {'status':'Otillräcklig historik'}
    ema9 = close.ewm(span=9,adjust=False).mean()
    ema21 = close.ewm(span=21,adjust=False).mean()
    change = (float(after.Close.iloc[-1])/baseline-1)*100
    relative = float(after.Volume.iloc[-1])/normal
    opening=None
    from zoneinfo import ZoneInfo
    local=published.astimezone(ZoneInfo('Europe/Stockholm'))
    first=after.index[0].astimezone(ZoneInfo('Europe/Stockholm'))
    if local.hour<9 and first.date()==local.date() and first.hour==9 and first.minute==0 and 'Open' in after:
        import math
        value=float(after.Open.iloc[0])
        if math.isfinite(value) and value>0:opening=value
    return {'status':'OK','bar_end':end.isoformat(),'age_minutes':round(age,1),'baseline_close':baseline,'opening_price':opening,
            'close':float(after.Close.iloc[-1]),'interval_minutes':minutes,'change_pct':round(change,2),'relative_volume':round(relative,2),
            'momentum':'Positivt' if ema9.iloc[-1]>ema21.iloc[-1] else 'Negativt' if ema9.iloc[-1]<ema21.iloc[-1] else 'Neutralt',
            'reaction':'Positiv reaktion' if change>0 and relative>=1.5 and ema9.iloc[-1]>ema21.iloc[-1] else
                       'Negativ reaktion' if change<0 and relative>=1.5 and ema9.iloc[-1]<ema21.iloc[-1] else 'Ingen tydlig bekräftelse'}

def preserve_forecast(item,entry):
    """Rediscovering a news event is not a new initial forecast opportunity."""
    if item.get('engine_version')!='5.0':return
    from forecast_v50 import stamp as parse_stamp
    for key in ('forecast_v56','forecast_update_v56','reaction_v57','reaction_update_v57','forecast_v59','forecast_update_v59'):
        saved=entry.get('item',{}).get(key)
        if saved:item[key]=saved
    backfill55=entry.get('item',{}).get('forecast_backfill_v55')
    if backfill55:item['forecast_backfill_v55']=backfill55
    saved55=entry.get('item',{}).get('forecast_v55')
    if saved55:item['forecast_v55']=saved55
    saved54=entry.get('item',{}).get('forecast_v54')
    if saved54:item['forecast_v54']=saved54
    old=entry.get('item',{}).get('forecast_v50') or {}
    candidates=[f for f in (old,entry.get('forecast_update_v50') or {}) if f.get('version')=='5.0' and parse_stamp(f.get('at'))]
    if candidates:
        item['forecast_v50']=max(candidates,key=lambda f:parse_stamp(f['at']))
    else:
        item['forecast_v50']={'version':'5.0','status':'Tidigare upptäckt – inväntar ny kursobservation'}

def advance(state, items, config, now, fetch=quotes, collect=True):
    state = {k:v for k,v in state.items() if now-stamp(v['first_seen']) < timedelta(days=7)}
    companies = {c['name']:c for c in config['companies']}
    for item in items:
        if now-stamp(item['published']) >= timedelta(hours=24):
            continue
        from news_ai_pilot import same_news_event, deduplicate_news, news_event_key
        matched = [(k,e) for k,e in state.items() if not e.get('superseded_by')
                   and same_news_event(item,e['item'])]
        # Keep the first recorded event ID and observation anchor. Historical
        # duplicate observations remain archived, not mixed across baselines.
        if matched:
            key, entry = min(matched,key=lambda pair: stamp(pair[1]['first_seen']))
            compatible = [(k,e) for k,e in matched if same_news_event(entry['item'],e['item'])]
            old_items = [e['item'] for _,e in compatible]
            grouped = deduplicate_news([item]+old_items)
            if len(grouped)==1:
                group = grouped[0]
                # Current full text analysis is authoritative; retain a previously
                # available analysis if all current article retrievals failed.
                from news_ai_pilot import _swedish
                # Preserve a complete Swedish analysis if a later English-only
                # translation would replace it; keep the latest shadow context.
                preferred = next((x for x in old_items if _swedish(x) and x.get('article_status')=='ok' and x.get('article_text')),None)
                if preferred and not _swedish(item) and item.get('analysis_version')!='4.3':
                    group = dict(preferred, variants=group['variants'], variant_count=group['variant_count'],
                                 published=group['published'], publication_precision=group['publication_precision'])
                    if item.get('market_context'):
                        context=dict(item['market_context'])
                        if context.get('adjustment') is not None and isinstance(group.get('news_score'),(int,float)):
                            context['candidate_score']=max(0,min(100,group['news_score']+context['adjustment']))
                        group['market_context']=context
                elif item.get('article_status')=='ok' and item.get('article_text'):
                    group = dict(item, variants=group['variants'], variant_count=group['variant_count'],
                                 published=group['published'], publication_precision=group['publication_precision'])
                elif not group.get('article_text') and item.get('news_score') is not None:
                    group = dict(item, variants=group['variants'], variant_count=group['variant_count'])
                group['id'] = key
                # The scan timestamp may move; first_seen remains the original discovery.
                group['first_detected_at'] = entry['item'].get('first_detected_at') or entry['first_seen']
                group['event_key'] = news_event_key(group)
                item.update(group)
                preserve_forecast(item,entry)
                alerts = [e['directional_alert_sent'] for _,e in compatible if e.get('directional_alert_sent')]
                if alerts:
                    entry['directional_alert_sent'] = min(alerts,key=stamp)
                snapshots = [e['alert_snapshot'] for _,e in compatible if e.get('alert_snapshot',{}).get('sent_at')]
                if snapshots:
                    entry['alert_snapshot'] = min(snapshots,key=lambda x:stamp(x['sent_at']))
                pre_alerts = [e['pre_alert_sent'] for _,e in compatible if e.get('pre_alert_sent')]
                if pre_alerts:
                    entry['pre_alert_sent'] = min(pre_alerts,key=stamp)
                pre_snapshots = [e['pre_alert_snapshot'] for _,e in compatible if e.get('pre_alert_snapshot',{}).get('sent_at')]
                if pre_snapshots:
                    entry['pre_alert_snapshot'] = min(pre_snapshots,key=lambda x:stamp(x['sent_at']))
                updates = [e['momentum_update_sent'] for _,e in compatible if e.get('momentum_update_sent')]
                if updates:
                    entry['momentum_update_sent'] = min(updates,key=stamp)
                update_snapshots = [e['momentum_update_snapshot'] for _,e in compatible if e.get('momentum_update_snapshot',{}).get('sent_at')]
                if update_snapshots:
                    entry['momentum_update_snapshot'] = min(update_snapshots,key=lambda x:stamp(x['sent_at']))
                for other_key, other in compatible:
                    if other_key != key:
                        other['superseded_by'] = key
                entry['item'] = json.loads(json.dumps(item,default=str,ensure_ascii=False))
                continue
        key = item['id']
        if key not in state:
            item['first_detected_at'] = item.get('detected_at') or now.isoformat()
            from evaluation_journal import snapshot
            state[key] = {'first_seen':now.isoformat(),'item':json.loads(json.dumps(item,default=str,ensure_ascii=False)), 'observations':{}, 'evaluation_first':snapshot(item,now.isoformat())}
        elif not state[key].get('superseded_by') and item.get('news_score') is not None:
            preserve_forecast(item,state[key])
            state[key]['item'] = json.loads(json.dumps(item,default=str,ensure_ascii=False))
    if not collect:
        return state
    cache = {}
    for entry in state.values():
        if entry.get('superseded_by'):
            continue
        item = entry['item']
        anchor = trading_anchor(stamp(entry['first_seen']))
        if now-anchor >= timedelta(hours=24):
            continue
        elapsed = (now-anchor).total_seconds()/60
        due = [s for s in SLOTS if s<=elapsed and entry['observations'].get(str(s), {}).get('status') != 'OK']
        if not due:
            continue
        ticker = companies.get(item['company'],{}).get('ticker','').replace(' ','-')
        exact = item.get('publication_precision') == 'exact'
        baseline = stamp(item['published']) if exact else stamp(entry['first_seen'])
        for slot in due:
            target = anchor + timedelta(minutes=slot)
            result = {'status':'Börssymbol saknas'}
            if re.fullmatch(r'[A-Za-z0-9-]+',ticker):
                for interval, minutes in [('5m',5),('15m',15)]:
                    try:
                        key = (ticker,interval)
                        if key not in cache:
                            cache[key] = fetch(ticker+'.ST',interval)
                        result = observe(cache[key],baseline,now,minutes,target=target)
                        if result['status']=='OK':
                            break
                    except Exception as exc:
                        result = {'status':'Kursfel: '+type(exc).__name__}
            entry['observations'][str(slot)] = dict(result,checked_at=now.isoformat(),
                target_at=target.isoformat(), baseline_type='publication' if exact else 'detection',
                reconstructed=True)
    return state

def save_state(state,path=STATE):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(state,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    temp.replace(path)

