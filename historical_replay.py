"""Read-only exploratory event study. No orders, Telegram or production writes."""
import argparse, json, math, re
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import pandas as pd
from analysis_v4 import assess_v4
from news_ai_pilot import detailed_assessment, deduplicate_news, assess_impact
from company_context import order_comparison
from article_context import _repair_text, _garbled_count, swedish_summary

TZ=ZoneInfo('Europe/Stockholm')
START='2026-11-30'
END='2026-12-05'
THRESHOLDS=(50,60,70,80,90)

def stamp(v):
    try:
        dt=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError):
        return None

def exact_publication(item, body):
    pub=stamp(item.get('published'))
    if pub and item.get('publication_precision')=='exact':return pub
    # Only explicit MFN timestamp at the start of the archived article.
    if 'mfn.se/' not in item.get('url',''):return None
    found=re.search(r'\b(20\d{2}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})\b',body[:len(item.get('title',''))+150])
    if not found or found[1]!=str(item.get('published',''))[:10]:return None
    try:return datetime.fromisoformat(found[1]+'T'+found[2]).replace(tzinfo=TZ).astimezone(timezone.utc)
    except ValueError:return None

def prepare(state, config):
    names={c['name']:c for c in config['companies']}
    candidates=[]; excluded=Counter()
    for entry in state.values():
        if entry.get('superseded_by'):excluded['archived_duplicate']+=1;continue
        i=dict(entry['item'])
        if i.get('source')=='TED':excluded['procurement_unknown_time']+=1;continue
        body=_repair_text(i.get('article_text') or '')
        if i.get('article_status')!='ok' or len(body)<max(80,len(i.get('title',''))+35) or _garbled_count(body)>3:
            excluded['article_missing_or_encoding']+=1;continue
        pub=exact_publication(i,body)
        if pub is None:excluded['no_exact_publication']+=1;continue
        if not START<=pub.astimezone(TZ).date().isoformat()<END:excluded['outside_week']+=1;continue
        first=stamp(entry.get('first_seen'))
        if not first or first<pub:excluded['invalid_detection_time']+=1;continue
        ticker=names.get(i['company'],{}).get('ticker','').replace(' ','-')
        if not re.fullmatch(r'[A-Za-z0-9-]+',ticker):excluded['missing_ticker']+=1;continue
        i.update(published=pub,publication_precision='exact',article_text=body,article_status='ok',
                 _first_seen=first,_ticker=ticker+'.ST',_stored_score=i.get('news_score'),_stored_version=i.get('analysis_version'))
        candidates.append(i)
    dedup=deduplicate_news(candidates)
    excluded['deduplicated']=len(candidates)-len(dedup)
    assessed=[]
    for i in dedup:
        # Same archived document, no refreshed quote/profile inputs.
        article={'status':'ok','text':i['article_text']}
        p=i.get('company_profile') or {}
        i['summary_sv']=swedish_summary(i,article)
        i.update(assess_impact(dict(i,description=article['text'])))
        i['order_comparison']=order_comparison(i,p)
        legacy=detailed_assessment(i,article,p)
        result=assess_v4(i,article,p,legacy)
        i.update(result)
        # Earliest recorded arrival among variants that were already captured.
        members=[x for x in candidates if x['company']==i['company'] and
                 any(v.get('id')==x.get('id') or v.get('url')==x.get('url') for v in i.get('variants',[]))]
        if members:i['_first_seen']=min(x['_first_seen'] for x in members)
        assessed.append(i)
    # One trading opportunity per company and publication minute, not one
    # per translation. Retain the earliest identical headline on the same day
    # (e.g. later redistribution via a partner's press channel).
    unique=[]
    for i in sorted(assessed,key=lambda x:(x['published'],x['_first_seen'])):
        same=[x for x in unique if x['company']==i['company'] and
              x['published'].astimezone(TZ).date()==i['published'].astimezone(TZ).date() and
              x['title'].casefold().strip()==i['title'].casefold().strip()]
        if same:
            excluded['repeat_headline_same_day']+=1
            continue
        unique.append(i)
    return unique,dict(excluded)

def replay(frame, ready, side, horizon=60):
    """First 5-min open at/after ready; same-session full hour; no actual fill claim."""
    if frame is None or frame.empty or frame.index.tz is None:return None,'no_price_data'
    local=ready.astimezone(TZ)
    if local.weekday()>=5:return None,'outside_session'
    # News before opening is actionable only from opening. For after-close
    # announcements use next weekday opening (this week has no market holidays).
    # If not enough session time for a full hour, exclude rather than carry a position.
    opening=local.replace(hour=9,minute=0,second=0,microsecond=0)
    if (local.hour,local.minute)>=(17,30):
        opening+=timedelta(days=1)
        while opening.weekday()>=5:opening+=timedelta(days=1)
    if opening>local:
        start=pd.Timestamp(opening).tz_convert('UTC')
    else:
        start=pd.Timestamp(ready).ceil('5min')
        if start==pd.Timestamp(ready):start+=pd.Timedelta(minutes=5)
    if not START<=start.tz_convert(TZ).date().isoformat()<END:return None,'outside_week'
    end=start+pd.Timedelta(minutes=horizon)
    if end.tz_convert(TZ).time()>datetime.strptime('17:30','%H:%M').time():return None,'insufficient_session_time'
    frame=frame.sort_index()
    frame=frame.loc[~frame.index.duplicated(keep='last')]
    window=frame.loc[(frame.index>=start)&(frame.index<end)]
    if len(window)!=horizon//5 or window.index[0]!=start or window.index[-1]!=end-pd.Timedelta(minutes=5):
        return None,'missing_bars'
    if 'Stock Splits' in frame and (frame.loc[frame.index.tz_convert(TZ).date==start.tz_convert(TZ).date(),'Stock Splits'].fillna(0)!=0).any():
        return None,'split_day'
    prices=window[['Open','High','Low','Close']]
    if prices.isna().any().any() or (prices<=0).any().any() or not all(math.isfinite(float(x)) for x in prices.to_numpy().flatten()):
        return None,'invalid_prices'
    if window.Volume.iloc[0]<=0 or int((window.Volume>0).sum())<8:
        return None,'thin_trading'
    entry=float(window.Open.iloc[0])
    # Zero-volume bars cannot be used to claim a target hit.
    traded=window.loc[window.Volume>0]
    closes=[side*(float(v)/entry-1)*100 for v in traded.Close]
    if side==1:
        favorable=(float(traded.High.max())/entry-1)*100
        adverse=(float(traded.Low.min())/entry-1)*100
    else:
        favorable=(1-float(traded.Low.min())/entry)*100
        adverse=(1-float(traded.High.max())/entry)*100
    if max(abs(favorable),abs(adverse))>30:return None,'extreme_move_review'
    return dict(entry_at=start.isoformat(),entry=entry,best_close=round(max(closes),4),
                favorable=round(favorable,4),adverse=round(adverse,4),
                last=round(side*(float(window.Close.iloc[-1])/entry-1)*100,4),
                bars=len(window),traded_bars=len(traded)),None

def summary(rows):
    out=[]
    for side in ('ALL','BULL','BEAR'):
        for threshold in THRESHOLDS:
            sub=[x for x in rows if x['score']>=threshold and (side=='ALL' or x['side']==side)]
            n=len(sub)
            out.append(dict(side=side,threshold=threshold,n=n,hit_close=sum(x['best_close']>=2 for x in sub),
                            hit_intrabar=sum(x['favorable']>=2 for x in sub),
                            hit_cost_buffer=sum(x['best_close']>=2.4 for x in sub),
                            mean_close=round(sum(x['last'] for x in sub)/n,3) if n else None))
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default='historical_replay_result.json')
    args=parser.parse_args()
    state=json.loads(Path('news_followup_state.json').read_text())
    config=json.loads(Path('news_watchlist.json').read_text())
    items,excluded=prepare(state,config)
    directional_all=[i for i in items if i.get('direction') in ('Positiv','Negativ') and isinstance(i.get('news_score'),(int,float))]
    # A company with several simultaneous headlines is one exposure. Prefer
    # Swedish when possible; conflicting directional assessments are excluded.
    from news_ai_pilot import _swedish
    groups={}
    for i in directional_all:groups.setdefault((i['company'],i['published'].strftime('%Y-%m-%dT%H:%M')),[]).append(i)
    directional=[]
    for g in groups.values():
        if len({i['direction'] for i in g})>1:
            excluded['conflicting_simultaneous_direction']=excluded.get('conflicting_simultaneous_direction',0)+len(g)
            continue
        primary=max(g,key=lambda i:(_swedish(i),len(i.get('article_text',''))))
        directional.append(primary)
        excluded['simultaneous_same_company_exposure']=excluded.get('simultaneous_same_company_exposure',0)+len(g)-1
    # Only directional events are used for strategy statistics, including <50 as a reference.
    import yfinance as yf
    frames={}
    tickers=sorted({i['_ticker'] for i in directional})
    for start in range(0,len(tickers),8):
        batch=tickers[start:start+8]
        try:
            data=yf.download(batch,start=START,end=END,interval='5m',auto_adjust=False,
                             actions=True,group_by='ticker',threads=4,progress=False,timeout=12)
            for ticker in batch:
                f=data[ticker] if isinstance(data.columns,pd.MultiIndex) and ticker in data.columns.get_level_values(0) else data if len(batch)==1 and not isinstance(data.columns,pd.MultiIndex) else None
                if f is not None and not f.empty:frames[ticker]=f.dropna(subset=['Open','High','Low','Close','Volume'])
        except Exception as exc:
            print('PRICE_BATCH_ERROR',type(exc).__name__,batch)
    results={};skip={}
    for mode in ('actual_detection','publication_plus_5m'):
        rows=[];missing=Counter()
        for i in directional:
            ready=i['_first_seen'] if mode=='actual_detection' else i['published']+timedelta(minutes=5)
            if not START<=ready.astimezone(TZ).date().isoformat()<END:
                missing['outside_week']+=1;continue
            side=1 if i['direction']=='Positiv' else -1
            r,reason=replay(frames.get(i['_ticker']),ready,side)
            if reason:missing[reason]+=1;continue
            rows.append(dict(company=i['company'],title=i['title'],score=i['news_score'],
                             side='BULL' if side==1 else 'BEAR',kind=i.get('news_type'),
                             published=i['published'].isoformat(),ready=ready.isoformat(),**r))
        results[mode]=dict(summary=summary(rows),rows=rows)
        skip[mode]=dict(missing)
    paired_keys=set((x['company'],x['published']) for x in results['actual_detection']['rows']) & set((x['company'],x['published']) for x in results['publication_plus_5m']['rows'])
    paired={mode:summary([x for x in res['rows'] if (x['company'],x['published']) in paired_keys]) for mode,res in results.items()}
    result=dict(paired=paired,paired_count=len(paired_keys),method='Exploratory retrospective replay, not point-in-time validation or realized P&L',
                period=[START,END],archived=len(state),prepared=len(items),directional=len(directional),
                score_counts=dict(Counter(str(i.get('news_score')) for i in items)),
                direction_counts=dict(Counter(i.get('direction') for i in items)),
                tickers_requested=len(tickers),tickers_with_prices=len(frames),
                exclusions=excluded,skipped=skip,results=results,
                classified=[dict(company=i['company'],title=i['title'],score=i.get('news_score'),direction=i.get('direction'),
                                 published=i['published'].isoformat()) for i in items])
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('REPLAY_RESULT',json.dumps(result,ensure_ascii=False,allow_nan=False))
if __name__=='__main__':main()
