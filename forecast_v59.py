"""Offline-only inputs for entry-aware news forecasts. No trading or network calls."""
import json, math, re
from datetime import datetime, timedelta, time
from functools import lru_cache
from pathlib import Path
from statistics import median
from segment_v58 import label, category, stamp, num, historical_cases, TZ

ROOT=Path(__file__).parent
WAITS=(0,5,10,15,20,30,45,60,90,120,180,240,360)
HORIZONS=(15,30,60,120,240)
LARGE=('OMXS30','Large Cap')

@lru_cache(maxsize=4)
def read(name):
    try:return json.loads((ROOT/name).read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def symbol(item):
    raw=item.get('ticker') or (item.get('company_profile') or {}).get('symbol')
    if not raw:return ''
    raw=str(raw).replace(' ','-').upper()
    return raw if raw.endswith('.ST') else raw+'.ST'

def anchor(pub):
    a=pub.astimezone(TZ)
    if a.weekday()>=5 or a.time()>=time(17,30):
        a=(a+timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0)
        while a.weekday()>=5:a+=timedelta(days=1)
    return max(a,a.replace(hour=9,minute=0,second=0,microsecond=0))

def entry_wait(pub,now):
    a=anchor(pub)
    # First full 5-minute bar at least five minutes after the decision,
    # expressed as a conservative bucket relative to release / opening.
    elapsed=max(0,(now+timedelta(minutes=5)-a).total_seconds()/60)
    return next((w for w in WAITS if w>=elapsed),None)

def quantile(rows,q):
    rows=sorted((float(v),float(w)) for v,w in rows if num(v) and w>0)
    if not rows:return None
    target=sum(w for _,w in rows)*q
    cumulative=0
    for v,w in rows:
        cumulative+=w
        if cumulative>=target:return round(v,2)
    return round(rows[-1][0],2)

def expectation(item,cache=None):
    if category(item)!='Rapport':return None
    report=item.get('report_v58') or {}
    result={'status':report.get('expectation') or 'Ingen verifierad konsensus', 'comparison':None}
    pub=stamp(item.get('published'))
    if not pub or item.get('publication_precision')!='exact':return result
    cache=read('consensus_v59.json') if cache is None else cache
    candidates=[r for r in cache.get('snapshots',{}).get(symbol(item),[]) if stamp(r.get('at')) and stamp(r['at'])<pub and r.get('date')==pub.date().isoformat()]
    if not candidates:return result
    snap=max(candidates,key=lambda r:stamp(r['at']))
    result.update(source=snap.get('source'),asof=snap['at'],expected_revenue=snap.get('revenue'),expected_eps=snap.get('eps'),currency=snap.get('currency'),status='Förhandsestimat sparat; jämförbarhet ej verifierad')
    metric=(report.get('metrics') or {}).get('Omsättning') or {}
    evidence=str(metric.get('evidence',''))
    # Require explicit quarterly report and monetary scale/currency. Never
    # compare an annual or YTD total, or adjusted EPS of unknown basis.
    title=str(item.get('title',''))
    body=str(item.get('article_text',''))[:4500]
    quarter=re.search(r'\b(?:q[1-4]|kvartal(?:et)?|quarter)\b',title,re.I)
    section=re.search(r'\b(?:first|second|third|fourth|första|andra|tredje|fjärde)\s+(?:quarter|kvartalet)\b',body[:600],re.I)
    unit=re.search(r'\b(MSEK|MEUR|MUSD|MDSEK|BSEK|SEK\s+million|EUR\s+million|USD\s+million)\b',evidence,re.I)
    if quarter and section and unit and num(metric.get('actual')) and num(snap.get('revenue')) and snap['revenue']>0:
        u=unit.group(0).upper()
        currency='EUR' if 'EUR' in u else 'USD' if 'USD' in u else 'SEK'
        if currency==snap.get('currency'):
            actual=metric['actual']*(1e9 if u in ('MDSEK','BSEK') else 1e6)
            result.update(comparison=round(100*(actual/snap['revenue']-1),2),actual_revenue=actual,status='Omsättning mot sparat förhandsestimat (indikativt, period måste kontrolleras)')
    return result

def forecast(item,now,cases=None,consensus=None,broad=None):
    pub=stamp(item.get('published')); side=item.get('direction'); seg=label(item); ticker=symbol(item)
    out=dict(version='5.9',at=now.isoformat(),direction=side,segment=seg,ticker=ticker,
        kind=category(item),expectation=expectation(item,consensus),status='Bygger historik för entréprognosen',n=0)
    if not pub or item.get('publication_precision')!='exact' or not ticker or side not in ('Positiv','Negativ'):
        out['status']='Exakt tid, ticker eller riktning saknas';return out
    a=anchor(pub); wait=entry_wait(pub,now);phase='pre' if a>pub else 'intraday'
    out.update(wait=wait,phase=phase,entry_at=(a+timedelta(minutes=wait)).isoformat() if wait is not None else None)
    if wait is None or a+timedelta(minutes=wait)>=a.replace(hour=17,minute=30,second=0,microsecond=0):
        out['status']='För sent för jämförbar intradagsentré';return out
    cutoff=min(pub,now)
    broad=historical_cases() if broad is None else broad
    own=[c for c in broad if c.get('ticker')==ticker and stamp(c.get('available_at')) and stamp(c['available_at'])<cutoff]
    # Earlier scored 5.7 research adds a separate issuer timing profile.
    legacy=[c for c in read('reaction_history_v57.json').get('cases',[]) if c.get('ticker')==ticker and c.get('direction')==side and stamp(c.get('available_at')) and stamp(c['available_at'])<cutoff]
    if legacy:
        peaks=[c['total']['peak_minutes'] for c in legacy if num((c.get('total') or {}).get('peak_minutes'))]
        out['scored_company_reference']={'n':len(legacy),'peak_median':round(median(peaks),1) if peaks else None}
    if own:
        peaks=[c['peak_minutes'] for c in own if num(c.get('peak_minutes'))]
        out['company_reference']={'n':len(own),'peak_median':round(median(peaks),1) if peaks else None,'basis':'Blandade nyheter; inte riktningsprognos'}
    cases=read('forecast_cases_v59.json').get('cases',[]) if cases is None else cases
    ranked=[]
    for c in cases:
        available=stamp(c.get('available_at'))
        if not available or available>=cutoff or c.get('ticker')==ticker and c.get('published')==pub.isoformat():continue
        if c.get('direction')!=side or c.get('phase')!=phase:continue
        cs=c.get('segment')
        if cs!=seg and not (cs in LARGE and seg in LARGE):continue
        m=c.get('entries',{}).get(str(wait))
        if not m or not all(num(m.get(k)) for k in ('max','adverse','close','peak_minutes')):continue
        # The actual historical news score must have existed before the
        # corresponding hypothetical trade. A later alert cannot predict an earlier entry.
        signal_at=stamp(c.get('signal_at')); entry=stamp(m.get('entry'))
        if not signal_at or not entry or signal_at>entry:continue
        own_company=c.get('ticker')==ticker
        same_kind=c.get('kind')==out['kind']
        score=item.get('news_score'); other=c.get('score')
        if not num(other) or not num(score):continue
        if abs(score-other)>25:continue
        weight=(3 if own_company else 1)*(1 if same_kind else .45)*(1 if cs==seg else .65)*(1-abs(score-other)/50)
        ranked.append((c,m,weight,own_company,same_kind))
    # Similar verified pre-report surprises get extra weight as evidence accumulates.
    e=out.get('expectation') or {}
    surprise=e.get('comparison')
    if num(surprise):
        ranked=[(c,m,w*(1.4 if num((c.get('expectation') or {}).get('comparison')) and abs(surprise-c['expectation']['comparison'])<=5 else 1),own,same)
                for c,m,w,own,same in ranked]
    ranked.sort(key=lambda r:r[2],reverse=True)
    by_day={}
    for r in ranked:
        by_day.setdefault((r[0]['ticker'],r[0]['published'][:10]),r)
    ranked=list(by_day.values())[:100]
    weights=[x[2] for x in ranked];n=len(ranked)
    eff=sum(weights)**2/sum(w*w for w in weights) if weights else 0
    out.update(n=n,effective_n=round(eff,1),own_n=sum(r[3] for r in ranked),same_kind_n=sum(r[4] for r in ranked),companies=len({r[0]['ticker'] for r in ranked}))
    if n<5 or eff<4 or out['companies']<3:return out
    def q(k,p):return quantile([(m[k],w) for _,m,w,_,_ in ranked],p)
    def share(predicate):return round(100*sum(w for _,m,w,_,_ in ranked if predicate(m))/sum(weights),1)
    result={k:q(k,.5) for k in ('max','adverse','close','peak_minutes')}
    result.update(max_low=q('max',.1),max_high=q('max',.9),close_low=q('close',.1),close_high=q('close',.9),
        hit2=share(lambda m:m['max']>=2),sustained=share(lambda m:m['close']>=2 and m['close']>=m['max']/2),
        reversal=share(lambda m:m['max']>=2 and m['close']<=0))
    # Heuristic priority, not a probability, and never an alert filter.
    result['priority']=round(max(0,min(100,50+8*result['close']+3*result['max']-5*result['adverse'])))
    curve=[{'minute':0,'low':0,'mid':0,'high':0,'n':n}]
    for h in HORIZONS:
        rows=[(m.get('path',{}).get(str(h)),w) for _,m,w,_,_ in ranked if num(m.get('path',{}).get(str(h)))]
        if len(rows)>=5:
            curve.append(dict(minute=h,low=quantile(rows,.1),mid=quantile(rows,.5),high=quantile(rows,.9),n=len(rows)))
    # Returns measured in signal direction; convert to actual stock price direction in graph.
    if side=='Negativ':
        for p in curve:p.update(low=-p['high'],mid=-p['mid'],high=-p['low'])
    out.update(result=result,curve=curve,status='Historisk entrémodell · ännu ej framåtvaliderad')
    return out

def lines(f):
    if not f:return []
    r=f.get('result')
    result=[('Prognos 5.9',f.get('status','–'))]
    if r:
        sign='upp' if f.get('direction')=='Positiv' else 'ned'
        result.extend([('Kvarvarande potential',f"{sign} {r['max']:.1f}% median max · P10–P90 {r['max_low']:.1f}–{r['max_high']:.1f}%"),
            ('Vid stängning / motrörelse',f"{r['close']:+.1f}% i signalriktning / {r['adverse']:.1f}%"),
            ('Prioritet / uthållighet',f"{r['priority']}/100 (heuristik) · {r['sustained']:.0f}% historiskt uthålliga · {r['reversal']:.0f}% vände"),
            ('Entré / underlag',f"+{f['wait']} min från nyhet/öppning · n={f['n']} (egna {f['own_n']}) · topp efter ca {r['peak_minutes']:.0f} min")])
    else:result.append(('Jämförbara fall',f"{f.get('n',0)} · 5.7/5.8 ger separat historisk referens"))
    c=f.get('company_reference') or {}
    if c:result.append(('Bolagshistorik',f"{c['n']} blandade nyheter · mediantopp {c['peak_median']} min från nyhet/öppning"))
    c=f.get('scored_company_reference') or {}
    if c:result.append(('Egen riktningshistorik 5.7',f"{c['n']} fall · mediantopp {c['peak_median']} min"))
    e=f.get('expectation') or {}
    if e:
        msg=e.get('status','')
        if num(e.get('comparison')):msg+=f" · {e['comparison']:+.1f}% mot omsättningsestimat"
        if e.get('asof'):msg+=' · sparat '+e['asof'][:10]
        result.append(('Rapportförväntan',msg))
    return result
