"""Unvalidated historical reference, separate from approved ML forecasts."""
from datetime import timedelta
from functools import lru_cache
from statistics import median
from evaluation_journal import stamp,number,TZ
from knowledge_bank_v52 import read
@lru_cache(maxsize=1)
def history():
    return read('knowledge_bank_v52.json',{}),read('knowledge_archive_v52.json',{}),read('forecast_v50_cache.json',{})
def family(kind):
    k=str(kind or '').casefold()
    if any(x in k for x in ('förvärv','acquisition')):return 'acquisition'
    return k
def reference(item,now,h,data=None):
    bank,archive,cache=data if data is not None else history()
    pub=stamp(item.get('published'))
    direction=item.get('direction')
    if not pub or pub>now or direction not in ('Positiv','Negativ') or (item.get('risk_v49') or {}).get('forecast_hold'):return None
    kind=family(item.get('news_type'))
    if not kind:return None
    by={e['id']:e for e in archive.get('events',[]) if e.get('id')}
    seen=set(); matches=[]
    for r in sorted(bank.get('records',{}).values(),key=lambda x:stamp(x.get('published')) or now):
        t=stamp(r.get('published')); e=by.get(r['id'],{}); f=r.get('features') or {}
        if r.get('duplicate') or not t or t>=pub or r.get('publication_precision')!='exact':continue
        if family(f.get('kind') or e.get('kind'))!=kind or (f.get('direction') or e.get('direction'))!=direction:continue
        o=r.get('outcomes',{}).get(h,{})
        available=stamp(o.get('end') if h=='60m' else o.get('available_at'))
        if not available or available>=pub:continue
        if h=='60m':
            if r.get('feature_status')!='observed_first_scan':continue
            up,down=o.get('favorable_pct'),o.get('adverse_pct')
            close=(o.get('close_returns') or {}).get('60')
        else:
            up,down=o.get('max_up_pct'),o.get('max_down_pct')
            close=o.get('close_pct')
            if direction=='Negativ' and all(number(x) for x in (up,down,close)):up,down,close=-down,-up,-close
        if not all(number(x) for x in (up,down,close)) or not down<=0<=up:continue
        key=(r.get('company'),t.astimezone(TZ).date())
        if key in seen:continue
        seen.add(key);matches.append((up,down,close))
    n=len(matches)
    if n<12:return None
    ups=sorted(x[0] for x in matches)
    return dict(mid=median(ups),low=ups[int((n-1)*.1)],high=ups[int((n-1)*.9)],p_up2=sum(x[0]>=2 for x in matches)/n,p_down2=sum(x[1]<=-2 for x in matches)/n,median_adverse=median(x[1] for x in matches),expected_close=sum(x[2] for x in matches)/n,n=n,effective_n=n)
