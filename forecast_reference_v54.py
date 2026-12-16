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
    if n<5:return None
    ups=sorted(x[0] for x in matches)
    return dict(mid=median(ups),low=ups[int((n-1)*.1)],high=ups[int((n-1)*.9)],p_up2=sum(x[0]>=2 for x in matches)/n,p_down2=sum(x[1]<=-2 for x in matches)/n,median_adverse=median(x[1] for x in matches),expected_close=sum(x[2] for x in matches)/n,n=n,effective_n=n,reference_kind='Liknande nyheter',small_sample=n<12)

def price_reference(item,now,h,prices=None):
    """Company-specific historical movement envelope, NOT causal news prediction."""
    if h=='60m':return None
    pub=stamp(item.get('published'))
    if not pub or pub>now:return None
    from news_scanner import load_config
    company=item.get('company')
    ticker=(item.get('company_profile') or {}).get('symbol')
    if not ticker:
        ticker=next((str(c['ticker']).replace(' ','-')+'.ST' for c in load_config()['companies'] if c.get('name')==company and c.get('ticker')),None)
    if prices is None:prices=read('knowledge_prices_v52.json',{}).get('prices',{})
    day=pub.astimezone(TZ).date().isoformat()
    bars=sorted((b for b in prices.get(ticker,[]) if b[0]<day and len(b)==6 and all(number(x) for x in b[1:]) and 0<b[3]<=min(b[1],b[4])<=max(b[1],b[4])<=b[2] and b[5]>0),key=lambda b:b[0])[-250:]
    n=int(h[:-1]); matches=[]
    for i in range(0,len(bars)-n+1,n):
        path=bars[i:i+n];entry=path[0][1]
        up=max(0.,max(100*(b[2]/entry-1) for b in path));down=min(0.,min(100*(b[3]/entry-1) for b in path));close=100*(path[-1][4]/entry-1)
        if item.get('direction')=='Negativ':up,down,close=-down,-up,-close
        matches.append((up,down,close))
    count=len(matches)
    if count<12:return None
    ups=sorted(x[0] for x in matches)
    return dict(mid=median(ups),low=ups[int((count-1)*.1)],high=ups[int((count-1)*.9)],p_up2=sum(x[0]>=2 for x in matches)/count,p_down2=sum(x[1]<=-2 for x in matches)/count,median_adverse=median(x[1] for x in matches),expected_close=sum(x[2] for x in matches)/count,n=count,effective_n=count,reference_kind='Normal kursrörelse (ej nyhetseffekt)')
