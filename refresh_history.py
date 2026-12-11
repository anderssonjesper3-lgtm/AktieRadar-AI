"""Prepare daily historical data independently of live alerts."""
import json, math, re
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
    symbols=sorted({c['ticker'].replace(' ','-')+'.ST' for c in load_config()['companies']
                    if c.get('segment_verified') and re.fullmatch(r'[A-Za-z0-9 .-]+',c.get('ticker') or '')})
    def fetch(symbols, adjusted, target, names):
        good=0
        for offset in range(0,len(symbols),40):
            batch=symbols[offset:offset+40]
            try:
                frame=yf.download(batch,period='3mo',interval='1d',auto_adjust=adjusted,group_by='ticker',
                                  threads=4,progress=False,timeout=12)
                for symbol in batch:
                    try:
                        series=frame[symbol]['Close'] if frame.columns.nlevels>1 else frame['Close']
                        rows=[[idx.date().isoformat(),float(v)] for idx,v in series.items()
                              if idx.date().isoformat()<day and math.isfinite(float(v)) and float(v)>0]
                        if rows:
                            target[names(symbol)]=rows[-65:]
                            good+=1
                    except (KeyError,TypeError,ValueError):continue
            except Exception as exc:print('History batch failed:',type(exc).__name__,flush=True)
        return good
    good=fetch(symbols,True,prices,lambda x:x)
    fx_symbols=[c+'SEK=X' for c in ('USD','EUR','GBP','NOK','DKK')]
    good_fx=fetch(fx_symbols,False,fx,lambda x:x[:3])
    events=[e for e in archive_events(load_state(),old.get('events',[]))
            if stamp(e.get('published')) and now-stamp(e['published'])<=timedelta(days=90)]
    data=dict(generated_at=now.isoformat(),prices=prices,fx=fx,events=events,
              coverage=dict(requested=len(symbols),downloaded=good,fx_downloaded=good_fx))
    temp=CACHE.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    temp.replace(CACHE)
    print('History coverage:',data['coverage'],'archived news:',len(events),flush=True)

if __name__=='__main__':refresh()
