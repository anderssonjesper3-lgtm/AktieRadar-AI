import argparse
from guard_v62 import blocked
import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from news_scanner import load_config
from news_ai_pilot import run_news_only, news_event_key
from news_presentation import format_alert, momentum_candidate, decision_view, number
from segment_v58 import add_policy, policy
from radar_v64 import current_score, sent_decision

def shared_feed_health(diagnostics, shared, now):
    """Keep weekday freshness strict. Weekend fallback requires two independent hosts."""
    from urllib.parse import urlsplit
    feeds = [d for d in diagnostics if d['feed'] in shared and d['raw_items'] > 0]
    if any(d['status'] == 'OK' for d in feeds):
        return 'live'
    if now.astimezone(ZoneInfo('Europe/Stockholm')).weekday() >= 5:
        quiet = {urlsplit(d['feed']).hostname for d in feeds
                 if d['status'] == 'VARNING' and not d.get('error')
                 and d.get('warnings') == ['Inga poster inom tidsfönstret']}
        quiet.discard(None)
        if len(quiet) >= 2:
            return 'quiet_weekend'
    return 'failed'

def alert_text(item):
    return format_alert(item)

def fresh_for_alert(item, now, max_minutes):
    # A newly reclassified/recovered old document is not a new trading event.
    if item.get('publication_precision') != 'exact':
        return True
    try:
        published = datetime.fromisoformat(str(item['published']).replace('Z','+00:00'))
        return published.tzinfo is not None and timedelta(0) <= now-published <= timedelta(minutes=max_minutes)
    except (ValueError, KeyError, TypeError):
        return False

def concrete_trigger(item):
    """50–59: require a specific event, not momentum or a generic headline."""
    from context_v43 import event_text
    title=item.get('title','').casefold()
    body=event_text(item)
    kind=item.get('news_type','')
    # Negative risks are not automatically positive commercial catalysts.
    if item.get('direction')=='Positiv' and re.search(r'vinstvarning|profit warning|akut likviditetsbrist|severe liquidity constraints|going concern',title):
        return False
    if re.search(r'non.binding|icke.bindande|avsiktsförklaring|letter of intent|no guaranteed (?:volume|orders)|utan garanterad volym|subject to (?:contract signing|final agreement)|villkorat av avtalstecknande',title+' '+body[:1500]):
        return False
    if (item.get('classifier_v47') or {}).get('concrete'):
        return True
    if kind=='Order':
        if re.search(r'\b(?:lån|låneavtal|loan|refinancing|refinansiering|avyttra|avyttring|divest|divestment|hyresavtal|lease agreements?)\b',title):
            return False
        return bool(re.search(r'\b(?:orders?|följdorder|beställning(?:ar)?)\b',title)
                    or re.search(r'(?:has signed|has entered into|tecknat|skrivit|ingått).{0,110}(?:contract|agreement|avtal).{0,130}(?:customer|provider|distribution|kund|leverantör|distributör|aktör|operatör)',body[:2500])
                    or (item.get('decision_metrics') or {}).get('amount'))
    if kind in ('Produktlansering','Kommersiell produktlansering','Kommersiell milstolpe'):
        if re.search(r'planerad lansering|planned launch|launch planned|prototype|prototyp|pilotprojekt|pre.order|förhandsbokning',title):
            return False
        return bool(re.search(r'lanserar i dag|lanserar idag|today announces the release|launches today|now available|available (?:today|now)|finns tillgänglig|har lanserat|announces a major update|announces the launch',body[:2500]))
    if kind=='Patent / immaterialrätt':
        return bool(re.search(r'notice of allowance|beviljat patent|patent granted|patent has been granted|förhandsbesked om godkännande',body[:2500]))
    if kind=='Strategiskt partnerskap':
        return bool(item.get('v43_news_only_score',0) and item['v43_news_only_score']>=65)
    if item.get('direction')=='Negativ':
        return bool(re.search(r'vinstvarning|profit warning|sänker prognosen|lowers? (?:its )?guidance|withdraws guidance|kapitalbrist|going concern|konkurs|bankruptcy|förlorar.{0,60}(?:order|avtal)|loses.{0,60}(?:order|contract)',title))
    return False


def yellow_candidate(item, entry, now, seen):
    """Early directional alert, distinct from the existing confirmed alert."""
    if not entry or entry.get('superseded_by') or entry.get('pre_alert_sent') or entry.get('directional_alert_sent'):
        return False
    score = item.get('news_score')
    if not number(score) or not 50 <= score < 70 or item.get('direction') not in ('Positiv', 'Negativ'):
        return False
    if item.get('article_status') != 'ok' or not item.get('article_text') or item.get('confidence') not in ('Medel', 'Hög'):
        return False
    if score < 60 and not concrete_trigger(item):
        return False
    if item.get('publication_precision') != 'exact' or not fresh_for_alert(item, now, 45):
        return False
    try:
        first = datetime.fromisoformat(str(entry['first_seen']).replace('Z','+00:00'))
        if first.tzinfo is None or not timedelta(0) <= now-first <= timedelta(minutes=45):
            return False
    except (ValueError, KeyError, TypeError):
        return False
    event = news_event_key(item)
    return 'yellow:' + event not in seen and 'direction:' + event not in seen


def reference_policy(item):
    """5.8 for BEAR or historical comparisons only. A failed comparison cannot veto BULL."""
    if item.get('direction')!='Positiv':return add_policy(item)
    try:return add_policy(item)
    except Exception as exc:
        print('5.8 comparison unavailable',type(exc).__name__,flush=True)
        item['segment_policy_v58']=dict(allowed=False,reasons=['Jämförelse saknas'])
        return item['segment_policy_v58']


def followup_item(item,entry):
    """Reuse the decision as sent. Current safety and direction can still veto it."""
    first=entry.get('pre_alert_snapshot') or entry.get('alert_snapshot') or {}
    view=first.get('view') or {}
    r=sent_decision(view)
    if blocked(item):return None
    if r:
        risk=item.get('risk_v49') or {}
        if (view.get('side')!='BULL' or item.get('direction')!='Positiv'
                or risk.get('forecast_hold') or risk.get('level') not in ('Låg identifierad','Förhöjd')
                or (item.get('reaction_v57') or {}).get('risk_reference')
                or ((item.get('forecast_v59') or {}).get('first60') or {}).get('hold')):
            return None
        return dict(item,radar64=r)
    if first.get('policy')=='news-first-v64':return None
    if item.get('segment_policy_v58') and not policy(item)['allowed']:return None
    return dict(item,radar64=None)


def momentum_update_candidate(item, entry, now, seen):
    """Never use momentum as the first notification; at most one follow-up."""
    if entry.get('superseded_by') or entry.get('momentum_update_sent'):
        return None
    snapshots=[s for s in (entry.get('pre_alert_snapshot'),entry.get('alert_snapshot'))
               if s and s.get('policy') in ('news-first-v43','news-first-v64') and s.get('sent_at')]
    if not snapshots or 'momentum-update:'+news_event_key(item) in seen:
        return None
    first=min(datetime.fromisoformat(s['sent_at']) for s in snapshots)
    if not timedelta(0)<=now-first<=timedelta(hours=3):
        return None
    # Compare only bars ending after an actual news notification.
    observations={}
    for k,o in entry.get('observations',{}).items():
        try:
            end=datetime.fromisoformat(str(o.get('bar_end')).replace('Z','+00:00'))
            if end.tzinfo and end>first:
                observations[k]=o
        except (ValueError,TypeError):
            continue
    return momentum_candidate(item,observations,now,allow_strong=True)


def interval_minutes(now):
    # News may arrive outside trading hours; keep the same target cadence.
    return 5

def scheduled_due(now):
    local = now.astimezone(ZoneInfo('Europe/Stockholm'))
    return local.minute % interval_minutes(now) == 2

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live-check', action='store_true')
    parser.add_argument('--send', action='store_true')
    parser.add_argument('--state', default='news_seen.json')
    parser.add_argument('--scheduled-at', help='ISO timestamp of intended schedule slot')
    args = parser.parse_args()
    if args.scheduled_at and not scheduled_due(datetime.fromisoformat(args.scheduled_at)):
        print('Outside selected polling interval')
        return
    started = datetime.now(timezone.utc)
    config = load_config()
    timing_path = Path('news_latency.json')
    timing = json.loads(timing_path.read_text()) if timing_path.exists() else []
    def record(event):
        timing.append(event)
        tmp = timing_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(timing[-2000:], ensure_ascii=False))
        tmp.replace(timing_path)
        print(json.dumps(event, ensure_ascii=False), flush=True)
    created = os.getenv('RADAR_RUN_CREATED_AT')
    run_created = datetime.fromisoformat(created.replace('Z', '+00:00')) if created else None
    record(dict(event='scan_started', scan_started=started.isoformat(), run_created_at=created, run_id=os.getenv('RADAR_RUN_ID'), trigger=os.getenv('RADAR_EVENT'), schedule_offset=2,
                run_creation_to_scan_seconds=(started-run_created).total_seconds() if run_created else None))
    if args.send:
        from telegram_transport import telegram_send
        state = Path(args.state)
        seen = set(json.loads(state.read_text())) if state.exists() else set()
        from news_followup import load_state
        for old in load_state().values():
            previous = old.get('item', {})
            if previous.get('id') in seen:
                seen.add(news_event_key(previous))
            if old.get('directional_alert_sent'):
                seen.add('direction:' + news_event_key(previous))
            if old.get('pre_alert_sent'):
                seen.add('yellow:' + news_event_key(previous))
            if old.get('momentum_update_sent'):
                seen.add('momentum-update:' + news_event_key(previous))
        def persist_seen():
            temp = state.with_suffix('.tmp')
            temp.write_text(json.dumps(sorted(seen)))
            temp.replace(state)

    from forecast_v50 import forecast as forecast50
    from forecast_v54 import forecast as forecast54
    from forecast_v55 import forecast as forecast55
    from forecast_v56 import forecast as forecast56
    from reaction_v57 import forecast as reaction57
    def add_reaction(item,obs=None):
        key='reaction_update_v57' if obs else 'reaction_v57'
        if not obs and item.get(key) and item[key].get('direction')==item.get('direction'):return
        try:item[key]=reaction57(item,datetime.now(timezone.utc),obs)
        except Exception as exc:print('Reaction 5.7 unavailable:',type(exc).__name__,flush=True)
    def add_history(item):
        if item.get('forecast_v55'):return
        try:item['forecast_v55']=forecast55(item,datetime.now(timezone.utc))
        except Exception as exc:
            print('Forecast 5.5 unavailable:',type(exc).__name__,flush=True)
    def add_individual(item,obs=None,retrospective=False):
        if not obs and item.get('forecast_v56'):return
        try:
            key='forecast_update_v56' if obs else 'forecast_v56'
            item[key]=forecast56(item,datetime.now(timezone.utc),obs,retrospective=retrospective)
        except Exception as exc:
            print('Forecast 5.6 unavailable:',type(exc).__name__,flush=True)
    from forecast_v59 import forecast as forecast59
    ticker_by_name={c['name']:c.get('ticker') for c in config['companies']}
    def add59(item,obs=None):
        try:
            item.setdefault('ticker',ticker_by_name.get(item.get('company')))
            key='forecast_update_v59' if obs else 'forecast_v59'
            now=datetime.now(timezone.utc)
            item[key]=forecast59(item,now)
            if not obs:
                from first_alert_v60 import attach
                attach(item,item[key],now)
        except Exception as exc:print('Forecast 5.9 unavailable:',type(exc).__name__,flush=True)
    def add_forecast(item,obs=None,phase=None):
        add59(item,obs)
        add_history(item)
        add_individual(item,obs)
        add_reaction(item,obs)
        try:item['forecast_v54']=forecast54(item,datetime.now(timezone.utc),obs)
        except Exception as exc:
            item['forecast_v54']={'version':'5.4','horizons':{}}
            print('Forecast 5.4 unavailable:',type(exc).__name__,flush=True)
        try:item['forecast_v50']=forecast50(item,datetime.now(timezone.utc).isoformat(),obs,phase=phase)
        except Exception as exc:
            item['forecast_v50']={'version':'5.0','status':'Prognosunderlag saknas'}
            print('Forecast 5.0 unavailable:',type(exc).__name__,flush=True)
    # Only send assessed directional alerts; retain all items for research.
    result = run_news_only(config, on_match=None, scope='press')
    from news_followup import advance, load_state, save_state, stamp
    previous_state = load_state()
    from market_context import attach_context
    from radar_v64 import second_pass,assess,candidate
    from catalyst_v62 import enrich,evaluate
    def prepare(items):
        attach_context(items, previous_state, config)
        for item in items:
            try:
                enrich(item)
                second_pass(item)
            except Exception as exc:print('6.2 facts unavailable',type(exc).__name__,flush=True)
        for item in items:
            if item.get('id') not in previous_state:
                add_history(item)
                add_individual(item)
            add_reaction(item)
            reference_policy(item)
            now=datetime.now(timezone.utc)
            if item.get('id') not in previous_state or fresh_for_alert(item,now,45):add59(item)
            try:
                item['radar62']=evaluate(item,now,concrete_trigger(item))
                item['radar64']=assess(item,now)
                if not item.get('basis64') and not blocked(item):
                    item['radar64']['legacy']=bool(item['radar62']['live'] or (
                        item['segment_policy_v58']['allowed'] and
                        (item.get('analysis_signal')=='VAKTA' or yellow_candidate(item,{'first_seen':now.isoformat()},now,set()))))
            except Exception as exc:print('6.4 unavailable',type(exc).__name__,flush=True)
    prepare(result['items'])
    followup = advance(previous_state, result['items'], config, datetime.now(timezone.utc), collect=False)
    save_state(followup)
    result.setdefault('timing',{})['ready_after']=round((datetime.now(timezone.utc)-started).total_seconds(),2)
    delivery68=None
    if args.send:
        from live_v68 import identities, sent
        aliases68=identities(followup,datetime.now(timezone.utc))
        seen.update(aliases68[id(e)] for e in followup.values() if sent(e) and id(e) in aliases68)
        for item in result['items']:
            if blocked(item):continue
            # All positive alerts use one final decision below. Keep BEAR unchanged.
            if item.get('direction')!='Negativ' or not add_policy(item)['allowed']:
                continue
            signal = item.get('analysis_signal')
            if signal not in ('VAKTA', 'BEAR – VAKTA') or not item.get('detected_at'):
                continue
            if not fresh_for_alert(item, datetime.now(timezone.utc), 45):
                continue
            entry = followup.get(item['id'])
            if aliases68.get(id(entry)) in seen:continue
            direction_key = 'direction:' + news_event_key(item)
            if not entry or entry.get('superseded_by') or entry.get('directional_alert_sent') or entry.get('pre_alert_sent') or direction_key in seen:
                continue
            if datetime.now(timezone.utc) - datetime.fromisoformat(entry['first_seen']) > timedelta(minutes=45):
                continue
            add_forecast(item,phase='alert')
            entry['item']['forecast_v50']=dict(item['forecast_v50'])
            entry['item']['forecast_v54']=dict(item['forecast_v54'])
            if item.get('forecast_v55'):entry['item']['forecast_v55']=dict(item['forecast_v55'])
            if item.get('forecast_v56'):entry['item']['forecast_v56']=dict(item['forecast_v56'])
            if item.get('forecast_v59'):entry['item']['forecast_v59']=dict(item['forecast_v59'])
            if item.get('reaction_v57'):entry['item']['reaction_v57']=dict(item['reaction_v57'])
            entry['item']['segment_policy_v58']=add_policy(item)
            if item.get('report_v58'):entry['item']['report_v58']=dict(item['report_v58'])
            if not entry['item']['segment_policy_v58']['allowed']:continue
            from zone_v63 import attach as attach_zone
            attach_zone(item)
            message = format_alert(item)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Directional alert failed:', type(exc).__name__, flush=True)
                continue
            if id(entry) in aliases68:seen.add(aliases68[id(entry)])
            seen.add(direction_key)
            persist_seen()
            entry['directional_alert_sent'] = datetime.now(timezone.utc).isoformat()
            entry['alert_snapshot'] = dict(sent_at=entry['directional_alert_sent'], mode='VAKTA', policy='news-first-v43',
                                           view=decision_view(item), text=message)
            record(dict(event='directional_telegram_confirmed', id=item['id'], confirmed=entry['directional_alert_sent'], detected_at=item.get('detected_at'), published=str(item['published']) if item.get('publication_precision') == 'exact' else None))
            save_state(followup)
    if args.send:
        # One initial alert per event. Momentum remains a separate follow-up.
        for item in result['items']:
            entry = followup.get(item['id'])
            now = datetime.now(timezone.utc)
            if blocked(item):continue
            if aliases68.get(id(entry)) in seen:continue
            bull=item.get('direction')=='Positiv'
            if bull:
                if not candidate(item,entry,now,seen,news_event_key(item)):continue
            elif not (add_policy(item)['allowed'] and yellow_candidate(item,entry,now,seen)):continue
            add_forecast(item,phase='alert')
            if bull:
                now=datetime.now(timezone.utc)
                item['radar64']=assess(item,now,item['radar64']['legacy'])
                if not candidate(item,entry,now,seen,news_event_key(item)):continue
                entry['item']['radar64']=item['radar64']
            ordinary=not bull or item['radar64']['route']=='Stark'
            entry['item']['forecast_v50']=dict(item['forecast_v50'])
            entry['item']['forecast_v54']=dict(item['forecast_v54'])
            if item.get('forecast_v55'):entry['item']['forecast_v55']=dict(item['forecast_v55'])
            if item.get('forecast_v56'):entry['item']['forecast_v56']=dict(item['forecast_v56'])
            if item.get('forecast_v59'):entry['item']['forecast_v59']=dict(item['forecast_v59'])
            if item.get('reaction_v57'):entry['item']['reaction_v57']=dict(item['reaction_v57'])
            entry['item']['segment_policy_v58']=reference_policy(item)
            if item.get('report_v58'):entry['item']['report_v58']=dict(item['report_v58'])
            from zone_v63 import attach as attach_zone
            attach_zone(item)
            if bull and not candidate(item,entry,datetime.now(timezone.utc),seen,news_event_key(item)):continue
            if bull:
                from day_v66 import attach
                attach(item,datetime.now(timezone.utc))
            message = format_alert(item, pre_alert=True)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Yellow alert failed:', type(exc).__name__, flush=True)
                continue
            confirmed = datetime.now(timezone.utc).isoformat()
            entry['pre_alert_sent'] = confirmed
            entry['pre_alert_snapshot'] = dict(sent_at=confirmed, mode='EXPLOSIV NYHET' if not ordinary else 'STARK 6.4' if bull else 'FÖRHANDSVAKTA', policy='news-first-v64' if bull else 'news-first-v43',
                                              view=decision_view(item), text=message)
            if id(entry) in aliases68:seen.add(aliases68[id(entry)])
            seen.add('yellow:' + news_event_key(item))
            persist_seen()
            record(dict(event='yellow_telegram_confirmed', id=item['id'], confirmed=confirmed,
                        detected_at=item.get('detected_at'), published=str(item['published']),
                        direction=item.get('direction'), score=current_score(item)))
            save_state(followup)
        from live_v68 import dispatch
        def persist68():
            persist_seen()
            save_state(followup)
        delivery68=dispatch(followup,started,seen,telegram_send,persist68,record)
    # TED has date-only timestamps and cannot qualify for immediate alerts.
    ted_started=datetime.now(timezone.utc)
    ted=run_news_only(config,on_match=None,scope='ted')
    if ted['items']:prepare(ted['items'])
    for k in ('items','diagnostics','failures'):result[k].extend(ted[k])
    result['duplicates']+=ted['duplicates']
    result['timing']['deferred_ted']=round((datetime.now(timezone.utc)-ted_started).total_seconds(),2)
    followup = advance(followup, ted['items'], config, datetime.now(timezone.utc))
    # Dynamic forecast is calculated only with a newly available, timestamped observation.
    from potential_v48 import latest_observation
    for entry in followup.values():
        if entry.get('superseded_by'):continue
        item=entry['item']; obs=latest_observation(entry)
        if obs and obs.get('bar_end')!= (entry.get('forecast_update_v50') or {}).get('quote_asof'):
            checked=stamp(obs['checked_at']) if obs.get('checked_at') else None
            end=stamp(obs['bar_end'])
            now=datetime.now(timezone.utc)
            if checked and timedelta(0)<=now-end<=timedelta(minutes=30) and checked<=now:
                add_forecast(item,obs)
                entry['forecast_update_v50']=dict(item['forecast_v50'],quote_asof=obs['bar_end'])
        update=entry.get('forecast_update_v50') or {}
        current=item.get('forecast_v50') or {}
        from forecast_v50 import stamp as forecast_stamp
        ut=forecast_stamp(update.get('at')); ct=forecast_stamp(current.get('at'))
        if ut and (not ct or ut>=ct) and timedelta(0)<=datetime.now(timezone.utc)-ut<=timedelta(minutes=30):
            item['forecast_v50']=update
    if args.send:
        now = datetime.now(timezone.utc)
        for entry in followup.values():
            if entry.get('superseded_by'):
                continue
            item = entry['item']
            frozen=followup_item(item,entry)
            if frozen is None:continue
            obs = momentum_update_candidate(frozen, entry, now, seen)
            if obs is None:
                continue
            add_forecast(item,obs)
            entry['forecast_update_v50']=dict(item['forecast_v50'],quote_asof=obs.get('bar_end'))
            frozen=followup_item(item,entry)
            if frozen is None:continue
            message = format_alert(frozen, obs, followup=True)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Momentum update failed:', type(exc).__name__, flush=True)
                continue
            seen.add('momentum-update:' + news_event_key(item))
            persist_seen()
            entry['momentum_update_sent'] = datetime.now(timezone.utc).isoformat()
            entry['momentum_update_snapshot'] = dict(sent_at=entry['momentum_update_sent'], mode='MOMENTUM UPPFÖLJNING',
                                           view=decision_view(frozen), text=message)
            record(dict(event='momentum_update_telegram_confirmed', id=item['id'], confirmed=entry['momentum_update_sent'],
                        direction=item.get('direction'), score=current_score(frozen), bar_end=obs.get('bar_end')))
            save_state(followup)
    from forecast_v55 import backfill_existing
    backfill_existing(followup,datetime.now(timezone.utc))
    from forecast_v56 import backfill_existing as backfill56
    backfill56(followup,datetime.now(timezone.utc))
    from reaction_v57 import backfill_existing as backfill57
    try:backfill57(followup,datetime.now(timezone.utc),latest_observation)
    except Exception as exc:print('Reaction 5.7 backfill unavailable:',type(exc).__name__,flush=True)
    if args.send:
        from alert_minutes import collect
        collect(followup,datetime.now(timezone.utc))
    save_state(followup)
    if args.send:
        try:
            from archive_v67 import collect as archive_signals
            archive_signals(followup,datetime.now(timezone.utc))
        except Exception as exc:
            print('Signal archive unavailable',type(exc).__name__,flush=True)
    shadow_status=None
    if args.send:
        try:
            from shadow_v68 import collect as shadow_collect
            shadow_status=shadow_collect(followup,datetime.now(timezone.utc))
        except Exception as exc:
            shadow_status={'error':type(exc).__name__}
            print('6.8 unavailable',shadow_status,flush=True)
    day69=None
    if args.send:
        try:
            from monitor_v69 import run as monitor_intraday
            day69=monitor_intraday(telegram_send)
        except Exception as exc:
            day69={'error':type(exc).__name__}
            print('6.9 unavailable',day69,flush=True)
    patterns=None
    if args.send:
        try:
            from monitor_v70 import run as analyse_patterns
            patterns=analyse_patterns()
        except Exception as exc:
            patterns={'error':type(exc).__name__}
            print('7.0 unavailable',patterns,flush=True)
    calendar71=None
    if args.send:
        try:
            from monitor_v71 import run as watch_calendar
            calendar71=watch_calendar(followup,config,telegram_send)
        except Exception as exc:
            calendar71={'error':type(exc).__name__}
            print('7.1 unavailable',calendar71,flush=True)
    record(dict(event='scan_finished', calendar71=calendar71, pattern70=patterns, intraday69=day69, shadow68=shadow_status, telegram68=delivery68, scan_started=started.isoformat(), run_id=os.getenv('RADAR_RUN_ID'), seconds=(datetime.now(timezone.utc)-started).total_seconds(), sources=len(result['diagnostics']), failures=len(result['failures']),
                eligible_count=result['eligible_count'], duplicates=result['duplicates'],
                assessed_v64=sum(bool(i.get('radar64')) for i in result['items']),
                selected_v64=sum((i.get('radar64') or {}).get('route') in ('Stark','Explosiv') for i in result['items']),
                routing_version='6.4.1',timing=result['timing'],selected_v58=sum(bool((i.get('segment_policy_v58') or {}).get('allowed')) for i in result['items']),
                classified_v47=sum(bool(i.get('classifier_v47')) for i in result['items']),
                unclassified=sum(i.get('news_score') is None for i in result['items']),
                diagnostics=[{k:d[k] for k in ('feed','status','raw_items','matched','warnings','error','recent_items') if k in d} for d in result['diagnostics']]))
    print(json.dumps(result, default=str, ensure_ascii=False))
    if args.live_check:
        shared = set(load_config().get('shared_feeds', []))
        health = shared_feed_health(result['diagnostics'], shared, datetime.now(timezone.utc))
        if health == 'quiet_weekend':
            print('::warning::Weekend: multiple feeds readable but no fresh shared entries. Check source diagnostics.')
        if health == 'failed':
            raise SystemExit('No verified live shared-feed entries')

if __name__ == '__main__':
    main()
