"""Persist radar state without rerunning Telegram or overwriting concurrent state."""
import json
import os
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

FILES = ('news_followup_state.json', 'news_seen.json', 'news_latency.json')

def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else datetime.min.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)

def merge_entry(local, remote):
    # Local scan is newer than its base, but preserve confirmed sends from both.
    result = dict(remote, **local)
    first = min((local, remote), key=lambda e: timestamp(e['first_seen']))
    result['first_seen'] = first['first_seen']
    if first.get('evaluation_first'):
        result['evaluation_first'] = first['evaluation_first']
    else:
        result.pop('evaluation_first',None)
    frozen=[(e.get('item') or {}).get('forecast_v55') for e in (local,remote) if e.get('first_seen')==result['first_seen']]
    frozen=[f for f in frozen if f and f.get('at')]
    if frozen:
        result['item']=dict(result.get('item') or {},forecast_v55=min(frozen,key=lambda f:timestamp(f.get('at'))))
    backfills=[(e.get('item') or {}).get('forecast_backfill_v55') for e in (local,remote)]
    backfills=[f for f in backfills if f and f.get('horizons')]
    if backfills:result['item']=dict(result.get('item') or {},forecast_backfill_v55=max(backfills,key=lambda f:timestamp(f.get('at'))))
    for key in ('forecast_v56','forecast_update_v56','reaction_v57','reaction_update_v57','forecast_v59','forecast_update_v59'):
        vals=[(e.get('item') or {}).get(key) for e in (local,remote) if e.get('first_seen')==result['first_seen']]
        vals=[x for x in vals if x and x.get('at')]
        if vals:
            chosen=(min if key in ('forecast_v56','reaction_v57','forecast_v59') else max)(vals,key=lambda x:timestamp(x.get('at')))
            result['item']=dict(result.get('item') or {},**{key:chosen})
    observations = {}
    for entry in (remote, local):
        if entry['first_seen'] != result['first_seen']:
            continue  # Slots have different anchors; do not mix them.
        for slot, obs in entry.get('observations', {}).items():
            old = observations.get(slot)
            if (old is None or
                (obs.get('status') == 'OK', timestamp(obs.get('checked_at'))) >
                (old.get('status') == 'OK', timestamp(old.get('checked_at')))):
                observations[slot] = obs
    result['observations'] = observations
    updates=[e['forecast_update_v50'] for e in (local,remote) if e.get('first_seen')==result['first_seen'] and e.get('forecast_update_v50')]
    if updates:result['forecast_update_v50']=max(updates,key=lambda x:timestamp(x.get('at')))
    else:result.pop('forecast_update_v50',None)
    for sent, snapshot in (('pre_alert_sent','pre_alert_snapshot'),
                           ('directional_alert_sent','alert_snapshot'),
                           ('momentum_update_sent','momentum_update_snapshot')):
        times = [e[sent] for e in (local,remote) if e.get(sent)]
        snaps = [e[snapshot] for e in (local,remote) if e.get(snapshot,{}).get('sent_at')]
        if times:
            result[sent] = min(times,key=timestamp)
        if snaps:
            result[snapshot] = min(snaps,key=lambda s:timestamp(s['sent_at']))
    return result

def merge_followup(base, local, remote):
    result = {}
    for key in sorted(set(base) | set(local) | set(remote)):
        b,l,r = base.get(key),local.get(key),remote.get(key)
        if l == b:
            chosen = r
        elif r == b or l == r:
            chosen = l
        elif l is None or r is None:
            chosen = l if r is None else r
        else:
            chosen = merge_entry(l,r)
        if chosen is not None:
            result[key] = chosen
    return result

def merge_latency(local,remote):
    # Full records are immutable; shared history is deduplicated.
    unique = {}
    for event in remote + local:
        unique[json.dumps(event, sort_keys=True, ensure_ascii=False)] = event
    return sorted(unique.values(),key=lambda e: timestamp(e.get('confirmed') or e.get('scan_started') or e.get('detected_at')))[-2000:]

def merge_file(name,base,local,remote):
    if local == base:
        return remote
    if remote == base or remote == local:
        return local
    if name == FILES[0]:
        return merge_followup(base,local,remote)
    if name == FILES[1]:
        return sorted(set(local) | set(remote))
    if name=='calendar71.json':
        from monitor_v71 import merge
        return merge(local,remote)
    if name.startswith('pattern70_'):
        from monitor_v70 import merge
        return merge(local,remote)
    if name.startswith('intraday69_'):
        from monitor_v69 import merge
        return merge(local,remote)
    if name.startswith('shadow68_'):
        from shadow_v68 import merge
        return merge(local,remote)
    if name.startswith('signal_cards_'):
        merged=dict(remote)
        for key,card in local.items():
            prior=remote.get(key)
            if not prior:
                merged[key]=card
                continue
            best=max((prior,card),key=lambda c:(bool(c.get('complete')),len(c.get('series',[])),c.get('tries',0)))
            result=dict(prior,**best)
            for field in ('mid','first','ref'):
                if prior.get(field) or card.get(field):
                    result[field]=prior.get(field) or card.get(field)
            result['alerts']=max((prior['alerts'],card['alerts']),key=len)
            merged[key]=result
        return merged
    return merge_latency(local,remote)

def git(*args, check=True):
    return subprocess.run(['git',*args],check=check,capture_output=True,text=True,encoding='utf-8')

def read_commit(ref,name):
    proc=git('show',f'{ref}:{name}',check=False)
    if proc.returncode:
        # Distinguish an absent file from other git errors.
        exists=git('ls-tree',ref,'--',name)
        if not exists.stdout.strip():
            return {} if name in (FILES[0],"calendar71.json") or name.startswith(('signal_cards_','shadow68_','intraday69_','pattern70_')) else []
        raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout)

def main():
    original=git('rev-parse','HEAD').stdout.strip()
    backup=Path(os.environ['RUNNER_TEMP'])/'radar-state-backup'
    backup.mkdir(parents=True,exist_ok=True)
    local={}
    base={}
    books=[p.name for prefix in ('signal_cards_', 'shadow68_') for p in Path('.').glob(prefix+'????-??.json')
           if git('status','--porcelain','--',p.name).stdout.strip()]
    books.extend(p.name for prefix in ('intraday69_','pattern70_') for p in Path('.').glob(prefix+'????-??-??.json')
                 if git('status','--porcelain','--',p.name).stdout.strip())
    if Path('calendar71.json').exists():books.append('calendar71.json')
    for name in (*FILES,*books):
        path=Path(name)
        if path.exists():
            (backup/name).write_bytes(path.read_bytes())
            local[name]=json.loads(path.read_text(encoding='utf-8'))
            base[name]=read_commit(original,name)
    (backup/'base_commit.txt').write_text(original+'\n')
    if not local or all(local[n]==base[n] for n in local):
        return
    git('config','user.name','news-radar[bot]')
    git('config','user.email','news-radar@users.noreply.github.com')
    # Retry only persistence; the scan and Telegram calls are never repeated.
    for attempt in range(5):
        git('fetch','origin','main')
        latest=git('rev-parse','origin/main').stdout.strip()
        merged={n:merge_file(n,base[n],local[n],read_commit(latest,n)) for n in local}
        git('reset','--hard',latest)
        for name,value in merged.items():
            Path(name).write_text(json.dumps(value,ensure_ascii=False,indent=2 if name==FILES[0] else None,allow_nan=False),encoding='utf-8')
        git('add','--',*local)
        diff=git('diff','--cached','--quiet',check=False)
        if diff.returncode==0:
            print('Observation state is already up to date.')
            return
        if diff.returncode!=1:
            raise RuntimeError(diff.stderr)
        git('commit','-m','Update news observation state')
        pushed=git('push','origin','HEAD:main',check=False)
        if pushed.returncode==0:
            print('Observation state saved successfully.')
            return
        print(f'Push attempt {attempt+1} failed: {pushed.stderr}',flush=True)
        time.sleep(2*(attempt+1))
    raise RuntimeError('Could not persist observation state; original scan backup retained.')

if __name__=='__main__':
    main()

