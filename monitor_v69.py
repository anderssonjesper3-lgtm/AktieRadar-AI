"""Intraday observations and confirmed transitions, isolated from first alerts."""
import json
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone,timedelta
from pathlib import Path
from day_v65 import MIN,end,regular
from reaction_v57 import stamp,inputs
from intraday_v69 import observe,evaluate,BUY,SELL,COST,MAX_AGE,ret
from archive_v67 import download
from news_presentation import price,pct

ROOT=Path(__file__).parent
PREFIX='intraday69_'

def read(path):
    return json.loads(path.read_text(encoding='utf8')) if path.exists() else {}

def save(path,book):
    data=json.dumps(book,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    if path.exists() and path.read_text(encoding='utf8')==data:return
    tmp=path.with_suffix('.tmp')
    tmp.write_text(data,encoding='utf8')
    tmp.replace(path)

def merge(local,remote):
    result=dict(remote)
    for k,item in local.items():
        if k not in remote:result[k]=item;continue
        other=remote[k]
        combined=dict(max((other,item),key=lambda a:(bool(a.get('closed')),a.get('checked',''))))
        snaps={s['at']:s for a in (item,other) for s in a['snapshots']}
        combined['snapshots']=sorted(snaps.values(),key=lambda s:s['at'])
        combined['alerts']={**item['alerts'],**other['alerts']}
        result[k]=combined
    return result

def minute(t):
    return (t.hour-9)*60+t.minute

def histories(directory,now):
    index={}
    def add(c,seq,known):
        start=stamp(c.get('start') or c.get('anchor'))
        if not start or not known or not regular(start) or not end(start)<=known<now or len(seq)<10:return
        key=c['company'],start.date()
        if key in index and index[key]['start']<=minute(start):return
        index[key]=dict(company=c['company'],start=minute(start),phase=c['phase'],kind=c.get('kind'),
                        segment=c.get('segment'),known=known,seq=seq)
    for c in inputs()[0]:
        if not c.get('minutes66') or c['direction']!='Positiv':continue
        a=stamp(c['anchor'])
        add(c,[(minute(a)+u,100+r) for u,r in c['minutes66']],stamp(c['available_at']))
    for path in sorted(directory.glob('shadow68_????-??.json'))[-3:]:
        for c in read(path).values():
            if c.get('line') and c.get('ref') and c.get('model_ok'):
                a=stamp(c['start'])
                add(c,[(minute(stamp(t)),100*p/c['ref']) for t,p in c['line']],end(a)+30*MIN)
    return list(index.values())

def window(values):
    return '–'.join(price(round(p,4)).removesuffix(' kr') for p in values)+' kr'

def message(c,r,d,now):
    m=r['model'];buy=d['status']==BUY
    lines=[('🟢 ' if buy else '🔵 ')+d['status'].upper()+' · 6.9',c['company']+' · Risk '+c['risk'],
           'Kurs '+price(round(r['p'],4))+' kl. '+stamp(r['at']).strftime('%H:%M')+
           ' · bedömd '+now.strftime('%H:%M')+' · kan vara fördröjd',d['reason']]
    if buy:
        lines.append('Entré '+window([r['buy'][0],d['ceiling']])+' · '+str(d['score'])+'/100')
        lines.append('Målområde '+window(r['sell']))
    else:
        lines.append('Tidigare målområde '+window(d['exit_zone']))
        lines.append('Gäller bara om du äger aktien.')
    lines.extend(['Scenario till stängning '+price(round(r['expected'],4))+' · '+str(m['n'])+' jämförelser',
                  'Kontrollera aktuellt pris och spread i Avanza. Ingen order läggs.'])
    return '\n'.join(lines)

def simulate(r,bars):
    """Time starts after the recorded decision. Same-minute sequences are unresolved."""
    start=stamp(r['recorded'])+3*MIN
    tail=[b for b in bars if b['t']>=start]
    if not tail:return {'status':'Ingen senare handel'}
    model=r.get('model')
    if not model:return {'status':'Saknar prognos'}
    out={'error':abs(ret(tail[-1]['close'],r['p'])-model['close']),
         'flat':abs(ret(tail[-1]['close'],r['p'])),
         'peak_error':abs(ret(max(b['high'] for b in tail),r['p'])-model['high'])}
    d=r['decision'];lo=r['buy'][0];hi=d['ceiling']
    if lo>hi or r['restricted'] or d['score'] is None:return dict(out,status='Ingen aktiv zon')
    def overlaps(b):return b['low']<=hi and b['high']>=lo
    i=next((i for i,b in enumerate(tail) if overlaps(b)),None)
    if i is None:return dict(out,status='Entrézon ej nådd')
    b=tail[i]
    out['touch']=b['t'].isoformat()
    # Only use a later traded open in the zone. Do not assume a limit fill on touch.
    if i+1==len(tail) or tail[i+1]['t']-b['t']>5*MIN or not lo<=tail[i+1]['open']<=hi:
        return dict(out,status='Zon berörd, ingen bekräftad simulering')
    seq=tail[i+1:];p=seq[0]['open'];target=r['sell'][0]
    hit=next((j for j,x in enumerate(seq) if x['high']>=target),None)
    down=next((j for j,x in enumerate(seq) if x['low']<=p*.98),None)
    order='Ingen nivå' if hit is None and down is None else (
        'Oklar ordning' if hit==down else 'Mål först' if hit is not None and (down is None or hit<down) else '−2 % först')
    out.update(status=order,fill=seq[0]['t'].isoformat(),price=p,
               close_net=ret(seq[-1]['close'],p)-COST,
               adverse=ret(min(x['low'] for x in seq[:hit+1] if x) if hit is not None else min(x['low'] for x in seq),p))
    if hit is not None:
        out['target_at']=seq[hit]['t'].isoformat()
        if hit!=down:out['target_net']=ret(target,p)-COST
    return out

def track(book,key,c,bars,now,history,notify,checkpoint,allow=True):
    start=stamp(c['start']);stop=end(start)
    seq=sorted((b for b in bars if b['volume']>0 and b['t']+MIN<=now and b['close']>0),key=lambda b:b['t'])
    post=[b for b in seq if start<=b['t']<stop]
    if not post:return 'empty'
    card=book.setdefault(key,dict(meta={k:c.get(k) for k in ('company','start','published','kind','title','url','ticker','risk','route','news','move','sent','first','restricted','warnings','ref')},
                                snapshots=[],alerts={},line=[]))
    if card.get('closed'):return 'closed'
    card['checked']=now.isoformat()
    if len(post)>=len(card['line']):card['line']=[[(b['t']+MIN).isoformat(),b['close']] for b in post]
    snaps=card['snapshots']
    if now>=stop:
        if now>=stop+30*MIN and post[-1]['t']>=stop-15*MIN and len(post)>=3:
            card['results']={x['at']:simulate(x,post) for x in snaps}
            card['closed']=post[-1]['close']
        return 'close'
    if snaps and stamp(snaps[-1]['at'])>=post[-1]['t']+MIN:return 'unchanged'
    r=observe(c,seq,now,history)
    if not r:return 'empty'
    prior=next((x for x in snaps if x['at']==card['alerts'].get(BUY,{}).get('quote')),None)
    d=evaluate(r,now,prior=prior)
    if SELL in card['alerts'] or (prior and stamp(r['at'])<=stamp(prior['recorded'])):
        d.update(status='Avvakta',score=None,reason='Dagens signalpar är avslutat.' if SELL in card['alerts'] else 'Inväntar kurs efter entrénotisen.')
    r['decision']=d
    snaps.append(r)
    kind=d['status']
    if not allow or kind not in (BUY,SELL) or kind in card['alerts']:return 'saved'
    if kind==SELL and BUY not in card['alerts']:return 'saved'
    if kind==BUY and SELL in card['alerts']:return 'saved'
    if kind==BUY and (len(snaps)<2 or snaps[-2]['decision']['status']!=BUY
        or not 1<=(stamp(r['at'])-stamp(snaps[-2]['at']))/MIN<=12):return 'saved'
    if kind==SELL and stamp(r['at'])<=stamp(card['alerts'][BUY]['time']):return 'saved'
    text=message(c,r,d,now)
    try:notify(text)
    except Exception as exc:
        print('6.9 Telegram unconfirmed',type(exc).__name__)
        return 'failed'
    card['alerts'][kind]=dict(time=now.isoformat(),quote=r['at'],text=text)
    checkpoint()
    return 'sent'

def run(notify,clock=lambda:datetime.now(timezone.utc),directory=ROOT,fetch=download):
    now=stamp(clock())
    status={'active':True,'sent':0,'failed':0,'tracked':0,'updated':0}
    today=now.date()
    if not regular(now) or now.hour<9 or now.hour>=21:return status
    events=read(directory/('shadow68_'+str(today)[:7]+'.json'))
    path=directory/(PREFIX+str(today)+'.json')
    book=read(path)
    jobs={}
    for key,c in events.items():
        start=stamp(c['start'])
        if start.date()!=today or not c.get('ticker') or now<start or book.get(key,{}).get('closed'):continue
        if not (c.get('sent') or c['route']!='Övrig' or c.get('observed_rise')):continue
        if now>=end(now)+30*MIN and key not in book:continue
        jobs.setdefault(c['ticker'],[]).append((key,c))
    if not jobs:return status
    history=histories(directory,now)
    status['tickers']=len(jobs)
    # Parallel I/O only. All decisions, persistence and sends are sequential.
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures={executor.submit(fetch,t):t for t in jobs}
        for job in as_completed(futures):
            ticker=futures[job]
            try:bars=job.result()
            except Exception:
                status['failed']+=1
                continue
            for key,c in jobs[ticker]:
                status['tracked']+=1
                try:
                    current=stamp(clock())
                    already=any(x['meta']['ticker']==ticker and x.get('alerts') and k!=key for k,x in book.items())
                    result=track(book,key,c,bars,current,history,notify,lambda:save(path,book),not already)
                    if result in ('saved','sent'):status['updated']+=1
                    if result in ('sent','failed','empty'):status[result]=status.get(result,0)+1
                except Exception as exc:
                    print('6.9 event',ticker,type(exc).__name__)
                    status['failed']+=1
    if book:save(path,book)
    return status
