"""Scheduled offline dataset and walk-forward evaluation; never sends Telegram."""
import json
from datetime import datetime,timedelta,timezone
from collections import defaultdict
from pathlib import Path
import pandas as pd
from forecast_v50 import PATH,load_cache,walk_forward,training_cases,build_models,stamp
from forecast_data_v50 import normalise,cases_for

def run():
    import yfinance as yf
    from evaluation_journal import load,ingest
    from news_followup import load_state
    from news_scanner import load_config
    now=datetime.now(timezone.utc)
    journal=ingest(load(),load_state(),load_config())
    old=load_cache()
    saved={r['id']:r for r in old.get('cases',[]) if stamp(r.get('at')) and now-stamp(r['at'])<=timedelta(days=180)}
    by=defaultdict(list)
    for row in journal['records'].values():
        t=stamp(row.get('first_seen'))
        if t and timedelta(0)<=now-t<=timedelta(days=28) and row.get('ticker') and not row.get('superseded_by'):
            by[row['ticker']].append(row)
    # Round-robin batches bound provider requests and allow later recovery.
    symbols=sorted(by); limit=100; offset=int(old.get('offset',0))%max(1,len(symbols))
    selected=(symbols[offset:]+symbols[:offset])[:limit]
    benchmark=[]
    try:benchmark=normalise(yf.Ticker('^OMX').history(period='30d',interval='5m',auto_adjust=False,timeout=12))
    except Exception:pass
    successful=0; usable_rows=0; candidate_rows=0; phase_counts={'initial':0,'alert':0,'update':0}
    for i in range(0,len(selected),20):
        batch=selected[i:i+20]
        try:
            data=yf.download(batch,period='30d',interval='5m',auto_adjust=False,group_by='ticker',threads=4,progress=False,timeout=12)
        except Exception as exc:
            print('Batch unavailable',type(exc).__name__,flush=True);continue
        for ticker in batch:
            try:bars=normalise(data[ticker] if data.columns.nlevels>1 else data)
            except (KeyError,TypeError,ValueError):continue
            if not bars:continue
            successful+=1
            for row in by[ticker]:
                candidate_rows+=1
                found=cases_for(row,bars,now,benchmark)
                if found:usable_rows+=1
                for case in found:
                    phase_counts[case['phase']]+=1
                    existing=saved.setdefault(case['id'],case)
                    # Add 2h outcome to existing frozen 60m case only if
                    # the original entry is identical; preserve all old labels.
                    old_out=existing['outcome']; new_out=case['outcome']
                    if old_out.get('entry_at')==new_out.get('entry_at') and old_out.get('entry')==new_out.get('entry') and new_out.get('end_120') and not old_out.get('end_120'):
                        old_out.setdefault('close_returns',{})['120']=new_out['close_returns']['120']
                        old_out['end_120']=new_out['end_120']
    # Discard cases whose source was subsequently identified as a duplicate.
    superseded={str(r['id']) for r in journal['records'].values() if r.get('superseded_by')}
    cases=[r for r in saved.values() if r['id'].rsplit(':',2)[0] not in superseded]
    cases.sort(key=lambda r:r['at'])
    # Bound historical cache; preserve chronology.
    cases=cases[-6000:]
    reports={}; coefficients={}
    for phase in ('initial','alert','update'):
        report=walk_forward(cases,phase)
        # Predictions retained in separate report for larger audit/export.
        reports[phase]=report
        coefficients[phase]=build_models(training_cases(cases,now.isoformat(),phase))
    obj=dict(version='5.0',generated_at=now.isoformat(),offset=(offset+len(selected))%max(1,len(symbols)),cases=cases,
        reports=reports,coefficients=coefficients,coverage=dict(symbols=len(symbols),requested=len(selected),downloaded=successful,eligible_news=sum(len(v) for v in by.values()),rows_with_download=candidate_rows,rows_with_usable_window=usable_rows,phase_counts=phase_counts))
    tmp=PATH.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8');tmp.replace(PATH)
    print(json.dumps({k:{'cases':v['cases'],'ready':v['ready'],'chosen':v['chosen'],'validated':v['validated']} for k,v in reports.items()},ensure_ascii=False),flush=True)
if __name__=='__main__':run()

