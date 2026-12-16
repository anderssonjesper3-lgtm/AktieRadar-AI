"""Reconstruct conservative 5-minute entry and outcome proxies; no invented bars."""
from datetime import datetime,timedelta,timezone
import math
from potential_v48 import stamp,TZ,finite
from forecast_v50 import at_features,side

def normalise(frame):
    if frame is None or frame.empty or frame.index.tz is None:return []
    rows=[]
    for t,r in frame.sort_index().iterrows():
        try:
            v=[float(r[k]) for k in ('Open','High','Low','Close','Volume')]
            if all(math.isfinite(x) for x in v) and min(v[:4])>0 and v[4]>=0 and v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1]:
                rows.append((t.to_pydatetime().astimezone(timezone.utc),*v))
        except (ValueError,TypeError,KeyError):continue
    return rows

def outcome(bars,anchor,sign,now,benchmark=(),publication=None):
    if not anchor:return None
    # One-minute reaction allowance; next complete bar opening is a hypothetical entry.
    earliest=anchor+timedelta(minutes=1)
    eligible=[b for b in bars if b[0]>=earliest and b[0]+timedelta(minutes=5)<=now]
    if not eligible:return None
    first=eligible[0]; start=first[0]; local=start.astimezone(TZ); a=anchor.astimezone(TZ)
    # No silently moving a missed intraday event to a later day.
    intraday=a.weekday()<5 and (9,0)<=(a.hour,a.minute)<(17,30)
    if intraday and (local.date()!=a.date() or start-earliest>timedelta(minutes=10)):return None
    if not intraday and ((local.hour,local.minute)!=(9,0) or start-anchor>timedelta(days=5)):return None
    if (local.hour,local.minute)<(9,0) or (local.hour,local.minute)>(16,30):return None
    window={b[0]:b for b in eligible if start<=b[0]<start+timedelta(minutes=60)}
    expected=[start+timedelta(minutes=5*i) for i in range(12)]
    if any(t not in window for t in expected):return None
    path=[window[t] for t in expected]
    if any(b[5]<=0 for b in path):return None
    entry=first[1]; best=0.; worst=0.; touch=None; touch_min=None
    for i,b in enumerate(path):
        good=100*sign*((b[2] if sign>0 else b[3])/entry-1)
        bad=100*sign*((b[3] if sign>0 else b[2])/entry-1)
        best=max(best,good); worst=min(worst,bad)
        if touch is None and (good>=2 or bad<=-2):
            touch='ambiguous' if good>=2 and bad<=-2 else 'up_first' if good>=2 else 'down_first'
            touch_min=5*(i+1)
    end=start+timedelta(minutes=60)
    out=dict(entry=entry,entry_at=start.isoformat(),end=end.isoformat(),favorable_pct=round(best,4),adverse_pct=round(worst,4),
        hit_up2=best>=2,hit_down2=worst<=-2,first_touch=touch or 'neither',touch_by_minutes=touch_min,
        net_sensitivity_05pct=round(best-.5,4),close_returns={str(m):round(100*sign*(path[m//5-1][4]/entry-1),4) for m in (5,15,30,60)})
    # Extra terminal-return horizon; do not extend the 60-minute excursion
    # or replace any existing model labels. Require 24 consecutive liquid bars
    # within the same trading session and no future/incomplete bars.
    extended={b[0]:b for b in eligible if start<=b[0]<start+timedelta(minutes=120)}
    times=[start+timedelta(minutes=5*i) for i in range(24)]
    if (local.hour,local.minute)<=(15,30) and all(t in extended and extended[t][5]>0 for t in times):
        final=extended[times[-1]]
        out['close_returns']['120']=round(100*sign*(final[4]/entry-1),4)
        out['end_120']=(start+timedelta(minutes=120)).isoformat()
    before=[b for b in bars if publication and b[0]+timedelta(minutes=5)<=publication and b[5]>0]
    if before:
        reference=before[-1][4];out['pre_news_reference']=reference
        out['entry_vs_news_pct']=round(100*(entry/reference-1),4)
        opening=next((b for b in bars if b[0].astimezone(TZ).date()==local.date() and (b[0].astimezone(TZ).hour,b[0].astimezone(TZ).minute)==(9,0)),None)
        if opening and publication.astimezone(TZ).date()==local.date() and publication.astimezone(TZ).hour<9:out['opening_gap_pct']=round(100*(opening[1]/reference-1),4)
    bm={b[0]:b for b in benchmark}
    if all(t in bm for t in expected):
        p=bm[start][1]
        out['market_adjusted_close_60_pct']=round(100*sign*((path[-1][4]/entry-1)-(bm[expected[-1]][4]/p-1)),4)
    return out

def cases_for(row,bars,now,benchmark=()):
    if row.get('superseded_by') or row.get('publication_precision')!='exact':return []
    first=row.get('first') or {}
    # Replayed scores are excluded; historical price bars are explicitly reconstructed.
    if first.get('source')!='first_scan':return []
    features=first.get('features_v50') or dict(company=row.get('company'),kind=first.get('news_type'),direction=first.get('direction'),score=first.get('news_score'))
    pub=stamp(row.get('published'))
    at=stamp(first.get('at') or row.get('first_seen'))
    if not pub or not at or at<pub:return []
    out=[]
    def add(phase,at,f,obs=None,anchor_kind='detection'):
        y=outcome(bars,at,side(f),now,benchmark,pub)
        if y:
            out.append(dict(id=str(row['id'])+':'+phase+':'+anchor_kind,phase=phase,anchor_kind=anchor_kind,at=at.isoformat(),
                available_at=y['end'],session=stamp(y['entry_at']).astimezone(TZ).date().isoformat(),
                features=at_features(f,pub,at,obs),outcome=y,source='reconstructed_5m'))
    # Initial model uses first detection uniformly, including unscored events.
    add('initial',at,features)
    alert=row.get('alert') or {}; a=stamp(alert.get('at'))
    if a and a>=pub:
        af=alert.get('features_v50') or dict(features,score=alert.get('score'),direction={'BULL':'Positiv','BEAR':'Negativ'}.get(alert.get('side'),features.get('direction')))
        add('alert',a,af,anchor_kind='telegram')
    # Dynamic forecast is trained only from data actually recorded as available at that time.
    samples=sorted((o for o in (row.get('samples') or {}).values() if stamp(o.get('checked_at')) and stamp(o.get('bar_end')) and finite(o.get('change_pct'))),key=lambda o:stamp(o['checked_at']))
    for obs in samples:
        checked=stamp(obs['checked_at']); end=stamp(obs['bar_end'])
        if pub<=end<=checked and at<=checked and timedelta(0)<=checked-end<=timedelta(minutes=30):
            add('update',checked,features,obs,anchor_kind='observed_update')
            break
    return out

