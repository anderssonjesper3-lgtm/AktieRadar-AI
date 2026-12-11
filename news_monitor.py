import argparse
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from news_scanner import load_config
from news_ai_pilot import run_news_only, news_event_key, generic_headline
from news_presentation import format_alert, momentum_candidate, decision_view, number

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

def yellow_candidate(item, entry, now, seen):
    """Early directional alert, distinct from the existing confirmed alert."""
    if not entry or entry.get('superseded_by') or entry.get('pre_alert_sent') or entry.get('directional_alert_sent'):
        return False
    score = item.get('news_score')
    if not number(score) or not 65 <= score < 70 or item.get('direction') not in ('Positiv', 'Negativ'):
        return False
    if item.get('article_status') != 'ok' or not item.get('article_text') or item.get('confidence') not in ('Medel', 'Hög'):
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
    notify = None
    if args.send:
        from aktieradar_telegram import telegram_send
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
        def persist_seen():
            temp = state.with_suffix('.tmp')
            temp.write_text(json.dumps(sorted(seen)))
            temp.replace(state)
        def notify(item):
            event = news_event_key(item)
            if generic_headline(item) or item['id'] in seen or event in seen:
                return
            detected = datetime.fromisoformat(item['detected_at'])
            published = item['published']
            exact = item.get('publication_precision') == 'exact'
            if exact and not timedelta(0) <= detected-published <= timedelta(hours=24):
                return
            local = ZoneInfo('Europe/Stockholm')
            pub = published.astimezone(local).strftime('%Y-%m-%d %H:%M') if exact else published.date().isoformat() + ' (exakt tid ej verifierad)'
            message = ('🔔 SNABBNOTIS – VAKTA | ' + item['company'] + '\n'
                       + item['title'] + '\nPublicerad: ' + pub
                       + '\nUpptäckt: ' + detected.astimezone(local).strftime('%H:%M:%S')
                       + '\n' + item['url'] + '\nPreliminär nyhet – djupanalys återstår, inte köpsignal.')
            sent_at = datetime.now(timezone.utc)
            try:
                telegram_send(message)
            except RuntimeError:
                print(json.dumps({'event':'telegram_failed','id':item['id']}), flush=True)
                return
            confirmed = datetime.now(timezone.utc)
            seen.update((item['id'], event))
            persist_seen()
            record({'event':'telegram_confirmed','id':item['id'],
                'published':published.isoformat() if exact else None,
                'publication_precision':item.get('publication_precision','unknown'),
                'scan_started':started.isoformat(),'detected_at':detected.isoformat(),
                'send_started':sent_at.isoformat(),'confirmed':confirmed.isoformat(),
                'detection_to_telegram_seconds':round((confirmed-detected).total_seconds(),3),
                'telegram_api_seconds':round((confirmed-sent_at).total_seconds(),3),
                'publication_to_telegram_seconds':round((confirmed-published).total_seconds(),1) if exact else None})
    # Only send assessed directional alerts; retain all items for research.
    result = run_news_only(config, on_match=None)
    from news_followup import advance, load_state, save_state, stamp
    previous_state = load_state()
    from market_context import attach_context
    attach_context(result['items'], previous_state, config)
    followup = advance(previous_state, result['items'], config, datetime.now(timezone.utc), collect=False)
    save_state(followup)
    if args.send:
        for item in result['items']:
            signal = item.get('analysis_signal')
            if signal not in ('VAKTA', 'BEAR – VAKTA') or not item.get('detected_at'):
                continue
            if not fresh_for_alert(item, datetime.now(timezone.utc), 45):
                continue
            entry = followup.get(item['id'])
            direction_key = 'direction:' + news_event_key(item)
            if not entry or entry.get('superseded_by') or entry.get('directional_alert_sent') or direction_key in seen:
                continue
            if datetime.now(timezone.utc) - datetime.fromisoformat(entry['first_seen']) > timedelta(minutes=45):
                continue
            message = format_alert(item)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Directional alert failed:', type(exc).__name__, flush=True)
                continue
            seen.add(direction_key)
            persist_seen()
            entry['directional_alert_sent'] = datetime.now(timezone.utc).isoformat()
            entry['alert_snapshot'] = dict(sent_at=entry['directional_alert_sent'], mode='VAKTA',
                                           view=decision_view(item), text=message)
            record(dict(event='directional_telegram_confirmed', id=item['id'], confirmed=entry['directional_alert_sent'], detected_at=item.get('detected_at'), published=str(item['published']) if item.get('publication_precision') == 'exact' else None))
            save_state(followup)
    if args.send:
        # Send preliminary yellow alerts before any price collection; use a
        # separate event key so an eventual green/red alert remains possible.
        for item in result['items']:
            entry = followup.get(item['id'])
            now = datetime.now(timezone.utc)
            if not yellow_candidate(item, entry, now, seen):
                continue
            message = format_alert(item, pre_alert=True)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Yellow alert failed:', type(exc).__name__, flush=True)
                continue
            confirmed = datetime.now(timezone.utc).isoformat()
            entry['pre_alert_sent'] = confirmed
            entry['pre_alert_snapshot'] = dict(sent_at=confirmed, mode='FÖRHANDSVAKTA',
                                              view=decision_view(item), text=message)
            seen.add('yellow:' + news_event_key(item))
            persist_seen()
            record(dict(event='yellow_telegram_confirmed', id=item['id'], confirmed=confirmed,
                        detected_at=item.get('detected_at'), published=str(item['published']),
                        direction=item.get('direction'), score=item.get('news_score')))
            save_state(followup)
    followup = advance(followup, [], config, datetime.now(timezone.utc))
    if args.send:
        now = datetime.now(timezone.utc)
        for entry in followup.values():
            if entry.get('superseded_by'):
                continue
            item = entry['item']
            score = item.get('news_score') or 0
            if not 50 <= score < 70 or item.get('direction') not in ('Positiv','Negativ'):
                continue
            if not fresh_for_alert(item, now, 120):
                continue
            if now - stamp(entry['first_seen']) > timedelta(minutes=120):
                continue
            direction_key = 'direction:' + news_event_key(item)
            if direction_key in seen or entry.get('directional_alert_sent'):
                continue
            obs = momentum_candidate(item, entry.get('observations', {}), now)
            if obs is None:
                continue
            message = format_alert(item, obs)
            try:
                telegram_send(message)
            except Exception as exc:
                print('Momentum alert failed:', type(exc).__name__, flush=True)
                continue
            seen.add(direction_key)
            persist_seen()
            entry['directional_alert_sent'] = datetime.now(timezone.utc).isoformat()
            entry['alert_snapshot'] = dict(sent_at=entry['directional_alert_sent'], mode='MOMENTUM VAKTA',
                                           view=decision_view(item), text=message)
            record(dict(event='momentum_telegram_confirmed', id=item['id'], confirmed=entry['directional_alert_sent'],
                        direction=item.get('direction'), score=score, bar_end=obs.get('bar_end')))
            save_state(followup)
    save_state(followup)
    record(dict(event='scan_finished', scan_started=started.isoformat(), run_id=os.getenv('RADAR_RUN_ID'), seconds=(datetime.now(timezone.utc)-started).total_seconds(), sources=len(result['diagnostics']), failures=len(result['failures']),
                eligible_count=result['eligible_count'], duplicates=result['duplicates'],
                diagnostics=[{k:d[k] for k in ('feed','status','raw_items','matched','warnings','error','recent_items') if k in d} for d in result['diagnostics']]))
    print(json.dumps(result, default=str, ensure_ascii=False))
    if args.live_check:
        shared = set(load_config().get('shared_feeds', []))
        if not any(d['feed'] in shared and d['status'] == 'OK' and d['raw_items'] > 0
                   for d in result['diagnostics']):
            raise SystemExit('No verified live shared-feed entries')

if __name__ == '__main__':
    main()
