"""Read-only, two-week experimental replay. No production writes or Telegram."""
import json, subprocess, math
from collections import Counter
from datetime import timedelta
from pathlib import Path
import pandas as pd
import historical_replay as old
from market_context import archive_events, evaluate_context, fx_snapshot, load_cache, stamp
from news_ai_pilot import detailed_assessment, deduplicate_news, _swedish, _apply_order_context_scores
from analysis_v4 import assess_v42

START='2026-11-30'
END='2026-12-12'
SNAPSHOT='3ca865486e4726345ac603caf88e2d4b7992e48f'
DELAYS=(1,5,10)
READING_MINUTES=3
COST_BUFFER_PCT=0.4

def main():
    old.START,old.END=START,END
    earlier=json.loads(subprocess.check_output(['git','show',SNAPSHOT+':news_followup_state.json'],text=True))
    current=json.loads(Path('news_followup_state.json').read_text())
    state=dict(earlier,**current)
    config=json.loads(Path('news_watchlist.json').read_text())
    items,excluded=old.prepare(state,config)
    cache=load_cache()
    history=archive_events(state,cache.get('events',[]))
    # Re-score archived text using current 4.2 rule set. Stored financial profiles
    # are not guaranteed point-in-time. This is exploratory, not a validated strategy.
    for i in items:
        p=dict(i.get('company_profile') or {})
        p['_fx_rates']=fx_snapshot(i['published'],cache)
        i['company_profile']=p
        article=dict(status='ok',text=i['article_text'])
        i.update(assess_v42(i,article,p,detailed_assessment(i,article,p)))
    # Same company and exact minute = one modeled exposure, not a duplicate trade.
    # Preserve separate distinct events in the historical archive.
    groups={}
    for i in items:
        if i.get('direction') not in ('Positiv','Negativ'):continue
        groups.setdefault((i['company'],i['published'].strftime('%Y-%m-%dT%H:%M')),[]).append(i)
    candidates=[]; repeated=set()
    for key,g in sorted(groups.items(),key=lambda x:x[0][1]):
        if len({i['direction'] for i in g})>1:continue
        i=max(g,key=lambda x:(_swedish(x),len(x.get('article_text',''))))
        repeat=(i['company'],i['published'].date(),i['title'].casefold().strip())
        if repeat in repeated:continue
        repeated.add(repeat)
        candidates.append(i)
    # No retrospective momentum assumptions: 50–64 are control cases, not
    # purported production alerts. Use only individually scored direct/yellow.
    for i in candidates:
        score=i.get('news_score',0)
        i['direct']=bool((65<=score<70 and i.get('confidence') in ('Medel','Hög')) or (score>=70 and i.get('analysis_signal') in ('VAKTA','BEAR – VAKTA')))
        i['market_context']=evaluate_context(i,i['_ticker'],history,cache)
    import yfinance as yf
    frames={}
    tickers=sorted({i['_ticker'] for i in candidates})
    for start in range(0,len(tickers),8):
        batch=tickers[start:start+8]
        try:
            frame=yf.download(batch,start=START,end=END,interval='5m',auto_adjust=False,actions=True,group_by='ticker',threads=4,progress=False,timeout=12)
            for ticker in batch:
                f=frame[ticker] if isinstance(frame.columns,pd.MultiIndex) and ticker in frame.columns.get_level_values(0) else frame if len(batch)==1 and not isinstance(frame.columns,pd.MultiIndex) else None
                if f is not None and not f.empty:frames[ticker]=f.dropna(subset=['Open','High','Low','Close','Volume'])
        except Exception as exc:print('PRICE_BATCH_ERROR',type(exc).__name__,flush=True)
    results=[]; missing=Counter()
    for i in candidates:
        side=1 if i['direction']=='Positiv' else -1
        context=i['market_context']
        research=context.get('research') or {}
        for delay in DELAYS:
            ready=i['published']+timedelta(minutes=delay+READING_MINUTES)
            row,why=old.replay(frames.get(i['_ticker']),ready,side)
            if why:
                missing[f'{delay}m:{why}']+=1
                continue
            results.append(dict(company=i['company'],title=i['title'],published=i['published'].isoformat(),side=i['direction'],score=i['news_score'],direct=i['direct'],delay=delay,
                novelty=research.get('novelty'),expectation=research.get('expectation',{}).get('label'),shadow_score=context.get('candidate_score'),returns=context.get('returns'),**row))
    summary=[]
    for delay in DELAYS:
        for gate in ('direct','all_directional'):
            group=[r for r in results if r['delay']==delay and (gate!='direct' or r['direct'])]
            summary.append(dict(delay=delay,group=gate,n=len(group),hit_2=sum(r['best_close']>=2 for r in group),
                hit_cost_buffer=sum(r['best_close']>=2+COST_BUFFER_PCT for r in group),
                mean_end=round(sum(r['last'] for r in group)/len(group),3) if group else None))
    # Matched delay cohort prevents changing coverage from masquerading as benefit.
    pairs=set.intersection(*[{(r['company'],r['published']) for r in results if r['delay']==d and r['direct']} for d in DELAYS])
    paired=[dict(delay=d,n=len(pairs),hits=sum(r['best_close']>=2+COST_BUFFER_PCT for r in results if r['delay']==d and (r['company'],r['published']) in pairs and r['direct'])) for d in DELAYS]
    # Feature comparisons use one fixed delay and the same eligible cohort.
    # Descriptive only: no fitted coefficients and no in-sample threshold optimization.
    cohort=[r for r in results if r['delay']==5 and r['direct']]
    feature_summary=[]
    for field in ('novelty','expectation'):
        for label in sorted({str(r.get(field) or 'Saknas') for r in cohort}):
            group=[r for r in cohort if str(r.get(field) or 'Saknas')==label]
            feature_summary.append(dict(feature=field,label=label,n=len(group),hits=sum(r['best_close']>=2+COST_BUFFER_PCT for r in group),
                mean_end=round(sum(r['last'] for r in group)/len(group),3)))
    out=dict(feature_summary=feature_summary,period=[START,END],reading_minutes=READING_MINUTES,cost_buffer_pct=COST_BUFFER_PCT,
        method='Exploratory: next 5-minute open after modeled notification and reading delay, 60 minutes, no simulated Smart Exit, no actual fill or spread verification. Direct/yellow only; momentum control group. Incomplete archive, stored profiles may be post-event. Extreme moves and incomplete bars excluded by existing replay.',
        prepared=len(items),directional=len(candidates),tickers_with_prices=len(frames),tickers_requested=len(tickers),excluded=excluded,missing=dict(missing),summary=summary,paired=paired,rows=results)
    Path('replay_v43_result.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
    print('V43_RESULT',json.dumps({k:v for k,v in out.items() if k!='rows'},ensure_ascii=False,allow_nan=False),flush=True)

if __name__=='__main__':main()
