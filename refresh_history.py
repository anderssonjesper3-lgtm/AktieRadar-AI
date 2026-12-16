"""Prepare daily historical data independently of live alerts."""
import json, math, re, subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from news_scanner import load_config
from news_followup import load_state
from market_context import CACHE, load_cache, archive_events, stamp, TZ

def refresh():
    import yfinance as yf
    now=datetime.now(timezone.utc)
    day=now.astimezone(TZ).date().isoformat()
    old=load_cache()
    prices=dict(old.get('prices',{}))
    fx=dict(old.get('fx',{}))
    daily=dict(old.get('daily_ohlcv',{}))
    raw_prices=dict(old.get('raw_prices',{}))
    symbols=sorted({c['ticker'].replace(' ','-')+'.ST' for c in load_config()['companies']
                    if c.get('segment_verified') and re.fullmatch(r'[A-Za-z0-9 .-]+',c.get('ticker') or '')})
    def fetch(symbols, adjusted, target, names, capture_daily=False):
        good=0
        for offset in range(0,len(symbols),40):
            batch=symbols[offset:offset+40]
            try:
                frame=yf.download(batch,period='3mo',interval='1d',auto_adjust=adjusted,group_by='ticker',
                                  threads=4,progress=False,timeout=12)
                for symbol in batch:
                    try:
                        block=frame[symbol] if frame.columns.nlevels>1 else frame
                        series=block['Close']
                        rows=[[idx.date().isoformat(),float(v)] for idx,v in series.items()
                              if idx.date().isoformat()<day and math.isfinite(float(v)) and float(v)>0]
                        if rows:
                            target[names(symbol)]=rows[-65:]
                            good+=1
                        if capture_daily:
                            bars=[[idx.date().isoformat(),float(row.High),float(row.Low),float(row.Close),float(row.Volume)] for idx,row in block.iterrows() if idx.date().isoformat()<day and all(math.isfinite(float(row[k])) for k in ('High','Low','Close','Volume')) and min(row.High,row.Low,row.Close)>0 and row.Volume>=0]
                            if bars:daily[symbol]=bars[-65:]
                    except (KeyError,TypeError,ValueError):continue
            except Exception as exc:print('History batch failed:',type(exc).__name__,flush=True)
        return good
    good=fetch(symbols,True,prices,lambda x:x,capture_daily=True)
    fetch(symbols,False,raw_prices,lambda x:x)
    fx_symbols=[c+'SEK=X' for c in ('USD','EUR','GBP','NOK','DKK')]
    good_fx=fetch(fx_symbols,False,fx,lambda x:x[:3])
    # Restore known prior snapshots without changing production observation state.
    # Exact publication can be recovered from archived MFN text, not invented.
    from historical_replay import exact_publication
    from news_ai_pilot import detailed_assessment
    from analysis_v4 import assess_v42
    from market_context import fx_snapshot
    recovered=old.get('events',[])
    snapshots=('42afe6f3398caa729ce7eca840a4bcf553a6b6ae','3ca865486e4726345ac603caf88e2d4b7992e48f')
    from evaluation_journal import load as load_evaluation, ingest, evaluate, save as save_evaluation
    try:
        evaluation=load_evaluation()
    except (OSError,ValueError) as exc:
        print('Evaluation journal unavailable; preserving existing file:',type(exc).__name__,flush=True)
        evaluation=None
    restored=0
    for sha in snapshots:
        try:
            raw=subprocess.check_output(['git','show',sha+':news_followup_state.json'],text=True,timeout=20)
            entries=json.loads(raw)
            if evaluation is not None and not evaluation.get('generated_at'):
                ingest(evaluation,entries,load_config())
            for e in entries.values():
                i=e.get('item',{})
                if i.get('publication_precision')!='exact':
                    pub=exact_publication(i,i.get('article_text') or '')
                    if pub:i.update(published=pub.isoformat(),publication_precision='exact')
                # Old archive entries may have an erroneous legacy news type or
                # missing currency/amount. Reclassify from the original text
                # and the stored financial profile, not current financials.
                body=i.get('article_text') or ''
                if i.get('publication_precision')=='exact' and i.get('article_status')=='ok' and len(body)>len(i.get('title',''))+35:
                    try:
                        profile=dict(i.get('company_profile') or {})
                        profile['_fx_rates']=fx_snapshot(i['published'],{'fx':fx})
                        article=dict(status='ok',text=body)
                        i.update(assess_v42(i,article,profile,detailed_assessment(i,article,profile)))
                    except (ValueError,TypeError,KeyError) as exc:
                        print('Archived classification unavailable:',i.get('id'),type(exc).__name__)
            recovered=archive_events(entries,recovered)
            restored+=1
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            print('Snapshot unavailable:',sha,type(exc).__name__)
    events=[e for e in archive_events(load_state(),recovered)
            if stamp(e.get('published')) and now-stamp(e['published'])<=timedelta(days=90)]
    from backfill_history import backfill
    progress=old.get('archive_progress',{})
    archive_coverage={}
    try:
        events,progress,archive_coverage=backfill(events,now,progress)
    except Exception as exc:
        print('Historical backfill unavailable:',type(exc).__name__,flush=True)
    data=dict(generated_at=now.isoformat(),prices=prices,raw_prices=raw_prices,fx=fx,events=events,daily_ohlcv=daily,
              archive_progress=progress,archive_coverage=archive_coverage,
              coverage=dict(requested=len(symbols),downloaded=good,fx_downloaded=good_fx,ohlcv_symbols=len(daily),restored_snapshots=restored))
    # Trend evaluation is isolated: never prevent the historical cache refresh.
    try:
        from trend_radar import update_journal
        data=update_journal(data,old,load_config(),load_state(),now)
    except Exception as exc:
        print('Trend journal unavailable:',type(exc).__name__,flush=True)
        for key in ('trend_journal','trend_active','trend_scan'):
            if key in old:data[key]=old[key]
    # Preserve the actual archived assessments before any later replay.
    if evaluation is not None and not evaluation.get('generated_at'):
        try:
            raw=subprocess.check_output(['git','show','da1334b39cd9e342c64b71eb346a864d26109624:news_followup_state.json'],text=True,timeout=20)
            ingest(evaluation,json.loads(raw),load_config())
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            print('Evaluation bootstrap incomplete:',type(exc).__name__,flush=True)
    try:
        if evaluation is not None:
            ingest(evaluation,load_state(),load_config())
            save_evaluation(evaluate(evaluation,data,now))
    except Exception as exc:
        print('Evaluation save unavailable:',type(exc).__name__,flush=True)
    temp=CACHE.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    temp.replace(CACHE)
    print('History coverage:',data['coverage'],'archived news:',len(events),'external backfill:',archive_coverage,flush=True)

if __name__=='__main__':refresh()
