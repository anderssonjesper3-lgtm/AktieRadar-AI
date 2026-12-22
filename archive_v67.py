"""Immutable notification snapshots and independent intraday observations."""
import json
from pathlib import Path
from day_v65 import MIN, end, regular
from reaction_v57 import stamp, anchor, inputs
from signal_data_v51 import signal_rows
from zone_v63 import ref_before, symbol

PREFIX = 'signal_cards_'

def create(row):
    item = row['item']
    sent, snap = row['sends'][0]
    v = snap.get('view') or {}
    z = v.get('zone63') or {}
    pub = stamp(item.get('published')) or stamp(sent)
    start = anchor(pub)
    first = v.get('day66')
    card = dict(id=stamp(sent).isoformat()+'|'+str(item.get('id') or item.get('event_key') or item.get('title')),
                sent=sent.isoformat(), published=pub.isoformat(), start=start.isoformat(),
                company=v.get('company') or item.get('company'), title=item.get('title'),
                ticker=z.get('ticker') or symbol(item), first=first, view=v,
                exact=item.get('publication_precision')=='exact',
                ref=z.get('ref') or (z.get('quote_before') or {}).get('ref'))
    if not card['ref']:
        prior=(row['entry'].get('alert_minutes') or {}).get('before') or {}
        t=stamp(prior.get('end'))
        if t and t<=pub and pub-t<=10*MIN:
            card['ref']=prior.get('price')
    return card

def replay(card, item):
    # For older alerts only. Never fill gaps in an actual saved curve.
    from day_v66 import initial
    v = card['view']
    if not card['first'] and v.get('side')=='BULL' and v.get('radar64') and card['exact']:
        frozen = dict(item, news_score=v.get('score'), news_type=v.get('kind'),
                      risk_v49=v.get('risk_v49') or item.get('risk_v49'))
        card['replay'] = initial(frozen, stamp(card['sent']), inputs())

def checkpoint(card):
    start = max(stamp(card['start']), stamp(card['sent']))
    left = end(start)-start
    if left < 60*MIN:
        return None
    return start+min(120*MIN, left/2)

def due(card, now):
    start = stamp(card['start'])
    if not (card['exact'] and card['ticker'] and regular(start)):
        return False
    if now >= end(start)+30*MIN:
        return not card.get('complete') and card.get('tries',0)<6 and (
            not card.get('attempt') or now-stamp(card['attempt'])>=30*MIN)
    target = checkpoint(card)
    return bool(target and target<=now<=min(target+40*MIN,end(start)-15*MIN)
                and not card.get('mid') and card['view'].get('side')=='BULL'
                and card['view'].get('radar64'))

def measure(card, row, now, bars):
    from day_ui_v65 import calculate
    start = stamp(card['start'])
    stop = end(start)
    bars = sorted((b for b in bars if b['t']+MIN<=now),key=lambda b:b['t'])
    ref = ref_before(stamp(card['published']),bars,1,max_age=10)
    if not card.get('ref') and ref:
        card['ref']=ref['ref']
    post = [b for b in bars if start<=b['t']<stop]
    if not post:
        return
    if now<stop:
        if card.get('mid') or not due(card,now):
            return
        model=calculate(row,now,[],lambda _:bars)
        if model.get('reason') or model['at']<checkpoint(card)-25*MIN:
            return
        card['mid']=dict({k:v for k,v in model.items() if k not in
                          ('initial','actual','start','at','path')},
                         at=model['at'].isoformat(), recorded=now.isoformat(),
                         path=[[u.isoformat(),v] for u,v in model['path']])
        if not card.get('ref'):
            card['ref']=model['base']
        return
    if now<stop+30*MIN or card.get('complete'):
        return
    # Retain minute extremes for evaluating each forecast over its own horizon.
    series=[[int((b['t']+MIN-stop)/MIN),round(b['close'],6),
             round(b['high'],6),round(b['low'],6)] for b in post]
    if len(series)>=len(card.get('series',[])):
        card['series']=series
        card['complete']=bool(card.get('ref') and post[0]['t']<=start+10*MIN
                              and post[-1]['t']+MIN>=stop-15*MIN and len(post)>=3)
        card['checked']=now.isoformat()

def download(ticker):
    from learn_v59 import bars_for
    from news_followup import quotes
    return bars_for(quotes(ticker,'1m'))

def collect(state, now, directory=Path('.'), fetch=download):
    now=stamp(now)
    books={}
    pending=[]
    for row in signal_rows(state,now,hours=7*24):
        seed=create(row)
        path=directory/(PREFIX+seed['start'][:7]+'.json')
        if path not in books:
            books[path]=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        book=books[path]
        card=book.setdefault(seed['id'],seed)
        card['alerts']=[dict(sent=t.isoformat(),text=s.get('text'),mode=s.get('mode'))
                        for t,s in row['sends']]
        if row['entry'].get('alert_minutes'):
            card['minutes']=row['entry']['alert_minutes']
        if card is seed:
            try:replay(card,row['item'])
            except Exception as exc:print('Archive replay',type(exc).__name__)
        if due(card,now):
            pending.append((card,row))
    cache={}
    for card,row in sorted(pending,key=lambda pair:(stamp(pair[0]['start']).date()!=now.date(),pair[0].get('tries',0))):
        ticker=card['ticker']
        if ticker not in cache and len(cache)>=2:
            continue
        if now>=end(stamp(card['start'])):
            card.update(tries=card.get('tries',0)+1,attempt=now.isoformat())
        try:
            if ticker not in cache:
                cache[ticker]=fetch(ticker)
            measure(card,row,now,cache[ticker])
        except Exception as exc:print('Archive quotes',ticker,type(exc).__name__)
    for path,book in books.items():
        data=json.dumps(book,ensure_ascii=False,allow_nan=False)
        if not path.exists() or path.read_text(encoding='utf8')!=data:
            tmp=path.with_suffix('.tmp')
            tmp.write_text(data,encoding='utf8')
            tmp.replace(path)
