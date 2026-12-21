"""Pure helpers for the unified radar; no network or order execution."""
from datetime import datetime, timedelta, timezone

def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return dt if dt.tzinfo else None
    except (ValueError, TypeError):
        return None

def symbol(company):
    ticker = str(company.get('ticker') or '').strip().replace(' ','-')
    return ticker+'.ST' if ticker else None

def exit_status(entry, generated_at, now):
    if not entry:
        return 'Ej bevakad', False
    a = entry.get('assessment') or {}
    g = timestamp(generated_at)
    bar = timestamp((a.get('quote') or {}).get('bar_end'))
    fresh = bool(g and bar and timedelta(0)<=now-g<=timedelta(minutes=30)
                 and timedelta(minutes=15)<=now-bar<=timedelta(minutes=45))
    return (a.get('status','DATA SAKNAS') if fresh else 'DATA SAKNAS / FÖRDRÖJD'), fresh

def combined_status(news, trend, exit_label, held=False):
    if exit_label in ('EXIT – OMPRÖVA','SÄKRA / OMPRÖVA'):
        return 'Exitvarning'
    if held:
        return 'Markerad position'
    if news and (news.get('news_score') or 0)>=70 and news.get('analysis_signal') in ('VAKTA','BEAR – VAKTA'):
        return 'BULL-kandidat' if news['analysis_signal']=='VAKTA' else 'BEAR-kandidat'
    if trend and trend.get('confirmed'):
        return 'Bekräftad trend'
    if trend and (trend.get('score') or 0)>=70:
        return 'Trendkandidat – obekräftad'
    return 'Bevaka'

def build_rows(config, news, trends, exits, held, now):
    # Use exact company names for news, stable exchange symbols for trend and exit.
    companies = {c['name']:symbol(c) for c in config.get('companies',[]) if c.get('name') and symbol(c)}
    names = {s:n for n,s in companies.items()}
    rows = {}
    def row(s, name):
        return rows.setdefault(s, dict(ticker=s,company=name,news=[],trend=None,exit=None,held=s in held))
    for n in news:
        name = n.get('company')
        if not name: continue
        s = companies.get(name) or 'news:'+name
        row(s,name)['news'].append(n)
    for t in trends:
        if t.get('ticker') and t.get('company'):
            row(t['ticker'],t['company'])['trend']=t
    for s,e in (exits.get('entries') or {}).items():
        s=e.get('ticker') or s
        if s and e.get('company'): row(s,e['company'])['exit']=e
    for s in held:
        if s in names: row(s,names[s])
    for r in rows.values():
        r['news'].sort(key=lambda n: timestamp(n.get('published')) or datetime.min.replace(tzinfo=timezone.utc),reverse=True)
        r['latest_news']=r['news'][0] if r['news'] else None
        r['exit_status'],r['exit_fresh']=exit_status(r['exit'],exits.get('generated_at'),now)
        r['status']=combined_status(r['latest_news'],r['trend'],r['exit_status'],r['held'])
    return sorted(rows.values(),key=lambda r:(not r['held'],r['status']!='Exitvarning',
                  -max((r['latest_news'] or {}).get('news_score') or 0,(r['trend'] or {}).get('score') or 0),r['company']))

def matches_filter(r, mode):
    if mode=='Alla':
        return bool(r['held'] or r['news'] or r['exit'] or (r['trend'] or {}).get('score',0)>=60)
    if mode=='Intradag': return bool(r['news'])
    if mode=='Trend': return bool((r['trend'] or {}).get('score',0)>=60)
    if mode=='Exit': return bool(r['exit'] or r['held'])
    if mode=='Markerade': return r['held']
    return False
