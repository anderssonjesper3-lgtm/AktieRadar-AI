"""5.3 prospective shadow journal and momentum datasets. Never sends alerts."""
from datetime import datetime,timezone,timedelta
from copy import deepcopy
from collections import Counter
import hashlib,json
from forecast_v53 import cases_for,forecasts,train_before,evaluate,stats,HORIZONS
from forecast_v50 import stamp,TZ,at_features,build_models,calibrated
from evaluation_journal import number,ingest
from knowledge_bank_v52 import read,write,daily_outcome

def observation(row,now):
    first=stamp((row.get('first') or {}).get('at')); pub=stamp(row.get('published'))
    if not first or not pub:return None
    samples=[]
    for o in row.get('samples',{}).values():
        end=stamp(o.get('bar_end')); checked=stamp(o.get('checked_at'))
        if end and checked and pub<=end<=checked<=now and first<=checked and checked-end<=timedelta(minutes=30) and number(o.get('change_pct')) and number(o.get('relative_volume')) and o['relative_volume']>=0:
            samples.append((checked,end,o))
    return min(samples,key=lambda x:(x[0],x[1]))[2] if samples else None

def momentum_bank(bank,journal,prices,intraday,now):
    records={}; by={s:{b[0]:b for b in bars} for s,bars in prices.items()}
    benchmark=by.get('^OMX',{}); sessions=sorted(benchmark)
    updates={c['id'].rsplit(':',2)[0]:c for c in intraday if c.get('phase')=='update'}
    for key,r in bank.get('records',{}).items():
        if r.get('duplicate') or r.get('feature_status')!='observed_first_scan':continue
        row=journal.get('records',{}).get(key,{})
        if row.get('superseded_by'):continue
        o=observation(row,now)
        if not o:continue
        at=stamp(o['checked_at'])
        f=at_features(r.get('features') or {},r['published'],at.isoformat(),o)
        rr=dict(r,at=at.isoformat(),features=f,quote_asof=o['bar_end'],outcomes={})
        for h in (1,3,5,10):
            y=daily_outcome(by.get(r.get('ticker'),{}),sessions,at,h,now,benchmark)
            if y:rr['outcomes'][str(h)+'d']=y
        u=updates.get(key)
        if u and stamp(u.get('at'))==at and u.get('features',{}).get('direction')==f.get('direction'):
            rr['outcomes']['60m']=u['outcome']
        records[key]=rr
    return {'records':records}

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()[:20]

def make_bundle(cases,report,now):
    if not report.get('ready'):return None
    rows=train_before(cases,now)
    chosen=report['chosen']
    coeff={d:build_models([r for r in rows if r['features']['direction']==d]) for d in ('Positiv','Negativ')}
    bundle=dict(version='5.3',trained_at=now.isoformat(),chosen=chosen,rows=rows,coeff=coeff,calibration=report.get('calibration',{}),validation=report['validated'])
    bundle['model_id']=fingerprint(bundle)
    return bundle

def predict(bundle,f):
    if not bundle or f.get('direction') not in ('Positiv','Negativ'):return None
    p=forecasts(f,bundle['rows'],bundle['coeff'][f['direction']]).get(bundle['chosen'])
    if not p:return None
    return dict(p,**{k:calibrated(p[k],b) for k,b in bundle['calibration'].items()})

def compare_candidate(incumbent,candidate,holdout):
    # A frozen incumbent and challenger may only be compared on cases
    # occurring after BOTH training timestamps, never on a reused holdout.
    if not incumbent:return False
    if not candidate:return False
    cutoff=max(stamp(incumbent['trained_at']),stamp(candidate['trained_at']))
    pairs=[]
    for c in holdout:
        if stamp(c['at'])<=cutoff:continue
        a=predict(incumbent,c['features']); b=predict(candidate,c['features'])
        if a and b:pairs.append(dict(outcome=c['outcome'],predictions={'old':a,'new':b}))
    if len(pairs)<30:return False
    a,b=stats(pairs,'old'),stats(pairs,'new')
    return b['brier']<a['brier'] and b['mae']<=a['mae'] and b['close_mae']<=a['close_mae'] and .65<=b['interval_coverage']<=.95

def append_forecast(journal,event,h,phase,bundle,now):
    # Forecast creation time is actual execution time; never backdate a prediction.
    anchor=stamp(event.get('at'))
    if not anchor or anchor>now or now-anchor>timedelta(minutes=30):return
    if phase=='update' and (not stamp(event.get('quote_asof')) or now-stamp(event['quote_asof'])>timedelta(minutes=30)):return
    if not bundle or stamp(bundle['trained_at'])>now:return
    if now-stamp(bundle['trained_at'])>timedelta(days=30):return
    key=f"{event['id']}:{phase}:{h}:{anchor.isoformat()}"
    if key in journal['predictions']:return
    p=predict(bundle,event.get('features') or {})
    if not p:return
    journal['predictions'][key]=dict(id=event['id'],phase=phase,horizon=h,at=now.isoformat(),feature_at=anchor.isoformat(),model_id=bundle['model_id'],features=deepcopy(event['features']),prediction=p,basis='next_5m_open_after_forecast' if h=='60m' else 'next_session_open_after_forecast',mode='shadow',quote_asof=event.get('quote_asof'))

def settle(journal,datasets,now):
    # Daily outcomes can be reused only when the actual forecast was made
    # before the same next-session open. Intraday requires a fresh anchor.
    for key,p in journal['predictions'].items():
        if key in journal['outcomes'] or p['horizon']=='60m':continue
        for c in datasets.get(p['phase'],{}).get(p['horizon'],[]):
            if c['id']!=p['id'] or stamp(c['available_at'])>now:continue
            if stamp(c['at']).astimezone(TZ).date()!=stamp(p['at']).astimezone(TZ).date():continue
            journal['outcomes'][key]=dict(evaluated_at=now.isoformat(),outcome=c['outcome'])
            break

def settle_intraday(journal,source,now,fetch=None):
    from forecast_data_v50 import normalise,outcome
    pending={}
    for key,p in journal['predictions'].items():
        at=stamp(p['at'])
        if p['horizon']!='60m' or key in journal['outcomes'] or not at or not timedelta(hours=2)<=now-at<=timedelta(days=28):continue
        row=source.get('records',{}).get(p['id'],{})
        if row.get('ticker') and not row.get('superseded_by'):pending.setdefault(row['ticker'],[]).append((key,p,row))
    if fetch is None:
        import yfinance as yf
        fetch=lambda s:normalise(yf.Ticker(s).history(period='30d',interval='5m',auto_adjust=False,timeout=12))
    from forecast_v50 import side
    for ticker,entries in list(pending.items())[:40]:
        try:bars=fetch(ticker)
        except Exception:continue
        for key,p,row in entries:
            y=outcome(bars,stamp(p['at']),side(p['features']),now,publication=stamp(row.get('published')))
            if y:journal['outcomes'][key]=dict(evaluated_at=now.isoformat(),outcome=dict(y,close_pct=y['close_returns']['60']))

def capture_live(now=None):
    from news_followup import load_state
    now=now or datetime.now(timezone.utc)
    registry=read('forecast_registry_v53.json',{'slots':{}})
    journal=read('forecast_journal_v53.json',{'version':'5.3','predictions':{},'outcomes':{}})
    for key,e in load_state().items():
        if e.get('superseded_by'):continue
        item=e.get('item') or {}; first=e.get('evaluation_first') or {}
        if first.get('source')!='first_scan' or item.get('publication_precision')!='exact' or (item.get('risk_v49') or {}).get('forecast_hold'):continue
        pub=stamp(item.get('published')); at=stamp(first.get('at'))
        if not pub or not at or not pub<=at<=now:continue
        f=first.get('features_v50') or {}
        if not number(f.get('score')) or f.get('direction') not in ('Positiv','Negativ'):continue
        event=dict(id=key,at=at.isoformat(),features=at_features(f,item['published'],at.isoformat()))
        o=observation(dict(first=first,published=item['published'],samples={k:v for k,v in e.get('observations',{}).items() if v.get('status')=='OK'}),now)
        for h in HORIZONS:
            for phase in ('initial','update'):
                if phase=='update' and not o:continue
                rr=event if phase=='initial' else dict(event,at=o['checked_at'],quote_asof=o['bar_end'],features=at_features(f,item['published'],o['checked_at'],o))
                slot=registry['slots'].get(phase+':'+h,{})
                append_forecast(journal,rr,h,phase,slot.get('incumbent'),now)
    write('forecast_journal_v53.json',journal)

def run():
    from news_followup import load_state
    from news_scanner import load_config
    now=datetime.now(timezone.utc)
    bank=read('knowledge_bank_v52.json',{})
    initial=read('forecast_v53_cases.json',{}).get('cases',{})
    source=ingest(read('evaluation_journal.json',{'schema':1,'records':{}}),load_state(),load_config())
    mb=momentum_bank(bank,source,read('knowledge_prices_v52.json',{}).get('prices',{}),read('forecast_v50_cache.json',{}).get('cases',[]),now)
    dynamic={h:cases_for(mb,h,now) for h in HORIZONS}
    datasets={'initial':initial,'update':dynamic}
    journal=read('forecast_journal_v53.json',{'version':'5.3','predictions':{},'outcomes':{}})
    registry=read('forecast_registry_v53.json',{'version':'5.3','slots':{}})
    report=read('forecast_v53_report.json',{})
    results={}
    for phase,ds in datasets.items():
        results[phase]={}
        for h in HORIZONS:
            cases=ds.get(h,[])
            r=evaluate(cases) if phase=='update' else report.get('reports',{}).get(h,{})
            slot=registry['slots'].setdefault(phase+':'+h,{})
            if not slot.get('incumbent') and r.get('ready'):
                slot['incumbent']=make_bundle(cases,r,now)
            elif slot.get('incumbent'):
                challenger=slot.get('challenger')
                if compare_candidate(slot['incumbent'],challenger,cases):
                    slot['incumbent']=challenger;slot.pop('challenger',None)
                if not slot.get('challenger') and r.get('ready'):
                    slot['challenger']=make_bundle(cases,r,now)
            results[phase][h]={'cases':len(cases),'status':r.get('status'),'ready':bool(r.get('ready')),'incumbent_id':(slot.get('incumbent') or {}).get('model_id'),'challenger_id':(slot.get('challenger') or {}).get('model_id')}
            events=bank.get('records',{}) if phase=='initial' else mb['records']
            for e in events.values():
                if not e.get('duplicate') and e.get('feature_status')=='observed_first_scan':
                    append_forecast(journal,e,h,phase,slot.get('incumbent'),now)
    settle(journal,datasets,now)
    settle_intraday(journal,source,now)
    pairs=[dict(predictions={'shadow':journal['predictions'][k]['prediction']},outcome=v['outcome']) for k,v in journal['outcomes'].items() if k in journal['predictions']]
    write('forecast_journal_v53.json',journal)
    write('forecast_registry_v53.json',registry)
    write('forecast_dynamic_v53.json',dict(version='5.3',generated_at=now.isoformat(),mode='shadow',live_forecast_authorized=False,results=results,journal_count=len(journal['predictions']),settled_count=len(journal['outcomes']),prospective_metrics={phase:{h:stats([dict(predictions={'shadow':journal['predictions'][k]['prediction']},outcome=v['outcome']) for k,v in journal['outcomes'].items() if k in journal['predictions'] and journal['predictions'][k]['phase']==phase and journal['predictions'][k]['horizon']==h],'shadow') for h in HORIZONS} for phase in ('initial','update')}))
    print(results)
if __name__=='__main__':
    import sys
    capture_live() if '--capture' in sys.argv else run()
