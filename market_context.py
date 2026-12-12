"""4.3 shadow context. No network calls in the alert path; no gate or score changes."""
import json, math, re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Stockholm')
CACHE = Path(__file__).with_name('market_history.json')

def stamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError):
        return None

def positive(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0

@lru_cache(maxsize=1)
def load_cache():
    try:
        data=json.loads(CACHE.read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def previous_values(rows, published):
    dt=stamp(published)
    if not dt:return []
    day=dt.astimezone(TZ).date().isoformat()
    return sorted({d:v for d,v in rows if isinstance(d,str) and d<day and positive(v)}.items())

def fx_snapshot(published, cache=None):
    cache=load_cache() if cache is None else cache
    dt=stamp(published)
    if not dt:return {}
    day=dt.astimezone(TZ).date()
    result={'SEK':{'rate':1.0,'date':day.isoformat(),'source':'SEK'}}
    for currency,rows in cache.get('fx',{}).items():
        values=previous_values(rows,published)
        if values and (day-datetime.fromisoformat(values[-1][0]).date()).days<=7:
            date,rate=values[-1]
            result[currency]={'rate':rate,'date':date,'source':'Yahoo Finance daily close '+currency+'SEK=X'}
    return result

def converted(value, source, target, rates):
    if source==target:return value
    a,b=rates.get(source,{}).get('rate'),rates.get(target,{}).get('rate')
    return value*a/b if positive(a) and positive(b) else None

def context_terms(text):
    text=(text or '').casefold()
    out=set()
    for label,pat in {
        'fordon':r'fordonsindustr|automotive|cv90',
        'försvar':r'försvars|defen[cs]e|military|militär|cyberarmour|cv90',
        'radarsensor':r'radarsensor|radar sensor|\ba121\b|\ba212\b',
        'sjukvård':r'sjukvård|healthcare|patient monitoring|patientmonitorering',
        'vätgas':r'vätgas|hydrogen',
        'distribution':r'distributör|distributor|distribution',
    }.items():
        if re.search(pat,text):out.add(label)
    out.update(re.findall(r'\b[a-z]{1,6}\d{2,5}[a-z]?\b',text))
    return sorted(out)

def compact_event(entry):
    i=entry.get('item',{})
    pub=stamp(i.get('published'))
    seen=stamp(entry.get('first_seen'))
    if entry.get('superseded_by') or not pub or not seen or i.get('publication_precision')!='exact':
        return None
    metrics=i.get('decision_metrics') or {}
    # Recover explicitly stated historical order amounts even if older
    # economic scoring did not extract them.
    if i.get('news_type')=='Order' and not positive(metrics.get('amount')):
        from analysis_v4 import contract_amount
        amount=contract_amount(i.get('title',''),i.get('article_text') or '')
        if amount:metrics=dict(metrics,amount=amount['amount'],currency=amount['currency'])
    from context_v43 import features
    obs=[]
    for o in entry.get('observations',{}).values():
        if o.get('status')=='OK' and stamp(o.get('bar_end')) and stamp(o.get('checked_at')) and isinstance(o.get('change_pct'),(int,float)) and math.isfinite(o['change_pct']):
            obs.append({k:o.get(k) for k in ('bar_end','checked_at','change_pct','relative_volume','baseline_type','close')})
    return dict(id=i.get('id'),company=i.get('company'),published=pub.isoformat(),first_seen=seen.isoformat(),
                title=i.get('title',''),url=i.get('url',''),kind=i.get('news_type'),direction=i.get('direction'),
                amount=metrics.get('amount'),currency=metrics.get('currency'),
                terms=context_terms(i.get('title','')+' '+(i.get('article_text') or '')[:1600]),
                observations=obs,features=features(i),source=i.get('source'),publication_precision='exact',
                archive_origin=entry.get('archive_origin','radar'),history_only=bool(entry.get('history_only')))

def archive_events(state, existing=None):
    out={x['id']:x for x in (existing or []) if x.get('id')}
    for key,entry in state.items():
        if entry.get('superseded_by'):
            out.pop(key,None)
            continue
        row=compact_event(entry)
        if row and row.get('id'):out[row['id']]=row
    # Deduplicate translations in historical counts, not merely identical IDs.
    from news_ai_pilot import same_news_event
    groups={}
    for raw in sorted(out.values(),key=lambda x:(x.get('published',''),x.get('first_seen',''))):
        row=dict(raw)
        k=(row.get('company'),row.get('published','')[:16])
        group=groups.setdefault(k,[])
        match=next((x for x in group if same_news_event(x,row)),None)
        if match is None:group.append(row)
        else:
            match['first_seen']=min(match['first_seen'],row['first_seen'])
            if len(row.get('observations',[]))>len(match.get('observations',[])):
                match['observations']=row['observations']
            if not match.get('amount') and row.get('amount'):
                match.update(amount=row['amount'],currency=row.get('currency'))
            if match.get('history_only') and not row.get('history_only'):
                match.update(history_only=False,archive_origin=row.get('archive_origin','radar'))
    return [r for g in groups.values() for r in g]

def evaluate_context(item, ticker, history, cache=None):
    cache=load_cache() if cache is None else cache
    pub=stamp(item.get('published'))
    out={'version':'4.3-shadow','status':'otillräckligt underlag','adjustment':None,'candidate_score':None,
         'returns':{},'prior_count_30d':0,'prior_count_90d':0,'similar_events':[],'notes':[],
         'history_start':None,'price_asof':None,'source':'Historiska dagskurser och radarns arkiverade nyheter; inte analytikerkonsensus.'}
    if not pub or item.get('publication_precision')!='exact':return out
    day=pub.astimezone(TZ).date()
    values=previous_values(cache.get('prices',{}).get(ticker,[]),pub)
    if values and (day-datetime.fromisoformat(values[-1][0]).date()).days<=7:
        out['price_asof']=values[-1][0]
        for n in (1,5,20):
            if len(values)>n:out['returns'][str(n)]=round(100*(values[-1][1]/values[-n-1][1]-1),2)
    side=item.get('direction')
    terms=set(context_terms(item.get('title','')+' '+(item.get('article_text') or '')[:1600]))
    prior=[]
    for row in history:
        t=stamp(row.get('published')); seen=stamp(row.get('first_seen'))
        if row.get('company')!=item.get('company') or not t or not seen or not (timedelta(0)<pub-t<=timedelta(days=90)) or seen>=pub:
            continue
        prior.append(row)
    prior.sort(key=lambda x:x['published'],reverse=True)
    out['prior_count_90d']=len(prior)
    out['prior_count_30d']=sum(pub-stamp(x['published'])<=timedelta(days=30) for x in prior)
    if prior:out['history_start']=prior[-1]['published'][:10]
    # Broad words such as "distribution" alone are not reliable comparables.
    # Require a sector or product overlap, and exclude mixed automotive/other sectors.
    def comparable(row):
        old=set(row.get('terms',[]))
        sectors={'fordon','försvar','sjukvård','vätgas'}
        if terms&sectors and old&sectors and not terms&old&sectors:return False
        return bool((terms&old)-{'distribution','radarsensor','distribution'})
    similar=[x for x in prior if x.get('kind')==item.get('news_type') and x.get('direction')==side and comparable(x)]
    from context_v43 import analyze
    out['research']=analyze(item,prior,similar,ticker,cache,pub)
    for x in similar[:3]:
        row={k:x.get(k) for k in ('title','published','url','amount','currency')}
        obs=[o for o in x.get('observations',[]) if stamp(o.get('bar_end')) and stamp(o.get('checked_at')) and stamp(o['bar_end'])<pub and stamp(o['checked_at'])<pub]
        if obs:row['observed_reaction_pct']=max(obs,key=lambda o:o['bar_end'])['change_pct']
        out['similar_events'].append(row)
    if similar:out['notes'].append('Liknande tidigare besked i radarns arkiv – kan påverka förväntningarna.')
    body=(item.get('title','')+' '+(item.get('article_text') or '')[:2000]).casefold()
    prior_reference=bool(re.search(r'tidigare aviserat|tidigare kommunicerat|previously announced|as announced|order.{0,100}(?:i november|in november)|order.{0,100}(?:veckor efter|weeks after)|uppföljande order|follow[- ]on order',body))
    if prior_reference:out['notes'].append('Bolaget hänvisar till tidigare besked/affär; graden av inprisning är okänd.')
    sign=1 if side=='Positiv' else -1 if side=='Negativ' else 0
    run=bool(sign and (sign*out['returns'].get('5',0)>=15 or sign*out['returns'].get('20',0)>=30))
    if run:out['notes'].append('Kraftig föregående kursrörelse i nyhetens riktning – möjlig risk för begränsad överraskning.')
    metrics=item.get('decision_metrics') or {}
    larger=any(positive(x.get('amount')) and positive(metrics.get('amount')) and x.get('currency')==metrics.get('currency') and x['amount']>=3*metrics['amount'] for x in similar)
    if larger:out['notes'].append('En liknande tidigare affär hade minst tre gånger större angivet värde.')
    # New detailed features remain separate from the existing experimental adjustment.
    # No automatic extra bonus or penalty until out-of-sample validation.
    # Deliberately conservative shadow hypothesis; no automatic penalty for a rally alone,
    # no bonus for a price decline or an empty archive. Calibrate only with out-of-sample tests.
    if out['returns'] or similar or prior_reference:
        out['status']='experimentellt underlag'
        adjustment=-(5 if prior_reference else 0)-(5 if larger else 0)-(8 if run and (similar or prior_reference) else 0)
        out['adjustment']=max(-20,adjustment)
        score=item.get('news_score')
        if isinstance(score,(int,float)) and not isinstance(score,bool):out['candidate_score']=max(0,min(100,score+out['adjustment']))
    return out

def attach_context(items, state, config, cache=None):
    cache=load_cache() if cache is None else cache
    history=archive_events(state,cache.get('events',[]))
    tickers={c['name']:c.get('ticker','').replace(' ','-')+'.ST' for c in config['companies']}
    for item in items:
        item['market_context']=evaluate_context(item,tickers.get(item['company'],''),history,cache)
