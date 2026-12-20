"""First alert only. Frozen outputs, no current quote or remote calls."""
from datetime import timedelta
import re
from forecast_v59 import num, stamp, quantile, LARGE, read
from reaction_v57 import target, choose, SLOTS

def caution(item):
    title = item.get('title','').lower()
    reasons = []
    if re.search(r'tidigare kommunicer|previously announced|previously disclosed', title):
        reasons.append('tidigare kommunicerad affär')
    if re.search(r'lansera|launch', title) and not item.get('order_comparison'):
        reasons.append('lansering utan verifierad orderstorlek')
    if re.search(r'fastighet|propert|real estate', title) and re.search(r'förvärv|acqui', title):
        reasons.append('kontrollera förvärvets resultateffekt')
    ctx = item.get('market_context') or {}
    pub = stamp(item.get('published'))
    if pub and str(ctx.get('price_asof') or '')[:10] < pub.date().isoformat() and ctx.get('price_asof'):
        returns = ctx.get('returns') or {}
        if item.get('direction')=='Positiv' and any(num(returns.get(k)) and returns[k]>=limit for k,limit in [('1',5),('5',10)]):
            reasons.append('stark tidigare uppgång, risk för rekyl')
    return reasons

def reference(t,wait,history):
    # No conditioning on the still unknown return up to entry.
    pool=[]
    for c in history:
        if not c.get('company') or c.get('segment') not in ('First North','Small Cap','Mid Cap',*LARGE):
            continue
        if (c['segment'] in LARGE)!=(t['segment'] in LARGE):continue
        point=next((x for x in c.get('checkpoints',[]) if x.get('elapsed')==wait),None)
        if point and num(point.get('reaction')):
            pool.append(dict(c,total=point))
    rows,scope=choose(t,pool)
    if not rows:return None
    def q(k,p=.5):return quantile([(m[k],w) for _,m,w in rows],p)
    def rate(test):return round(100*sum(w for _,m,w in rows if test(m))/sum(w for _,m,w in rows))
    return dict(n=len(rows),scope=scope,early=q('reaction'),max=q('favorable'),
        max_low=q('favorable',.1),max_high=q('favorable',.9),close=q('close'),
        adverse=q('adverse'),sustained=rate(lambda m:m['favorable']>=2 and m['close']>=m['favorable']/2),
        reversal=rate(lambda m:m['favorable']>=2 and m['close']<=0))

def attach(item,f,now,history=None):
    t=target(item,now,{})
    hold=bool((item.get('risk_v49') or {}).get('forecast_hold'))
    summary=dict(reasons=caution(item),hold=hold)
    f['first60']=summary
    if not t or not t['segment'] or not f.get('entry_at') or f.get('wait') is None:return
    if stamp(f['entry_at'])>=t['anchor'].replace(hour=17,minute=30,second=0,microsecond=0):return
    if hold:return
    if not f.get('result'):
        summary['range']=mixed_range(t,f['wait'],read('forecast_cases_v59.json').get('cases',[]))
    wait=f['wait']
    r=f.get('result')
    if r:
        model=dict(r,n=f['n'],scope='tidsstämplade signaler')
    else:
        wait=next((x for x in SLOTS if x>=max(5,wait)),None)
        if wait is None:return
        if history is None:
            archive=read('reaction_history_v57.json')
            when=stamp(archive.get('generated_at'))
            if not when or when>now:return
            history=archive.get('cases',[])
        model=reference(t,wait,history)
        if not model:return
    entry=t['anchor']+timedelta(minutes=wait)
    if entry<now or entry>=t['anchor'].replace(hour=17,minute=30,second=0,microsecond=0):return
    priority=round(max(0,min(100,50+8*model['close']+3*model['max']-5*model['adverse'])))
    profile=('Begränsad rörelse' if model['max']<1 else
             'Risk för tillbakagång' if model['close']<=0 or model['reversal']>=35 else
             'Uthållig rörelse' if model['close']>=model['max']/2 else 'Delvis rekyl')
    summary.update(model=model,wait=wait,entry_at=entry.isoformat(),priority=priority,
                   profile=profile,source='signal' if r else 'historik')

def lines(f):
    a=(f or {}).get('first60')
    if not a:return []
    m=a.get('model')
    rows=[]
    if not m:
        reason='Hög risk' if a['hold'] else 'För få jämförbara fall eller osäker entrétid'
        rows.append(('Första analys 6.0',reason+' · avstår från entrépoäng'))
        band=a.get('range')
        if band:
            rows.append(('Blandade nyheter',f"Från +{band['wait']} min till stängning · största rörelse åt valfritt håll, median {band['move']:.1f} % (n={band['n']}) · ingen riktning"))
    else:
        sign=-1 if f['direction']=='Negativ' else 1
        def pct(v):return f'{sign*v:+.1f} %'.replace('.',',')
        title='Entréprognos' if a['source']=='signal' else 'Historisk jämförelse'
        base='öppningen' if f['phase']=='pre' else 'publicering'
        rows=[(title+' 6.0',f"{a['profile']} · n={m['n']} · {m['scope']}"),
              ('Tänkt entré',f"{a['wait']} min efter {base} · utan livekurs")]
        if 'early' in m:rows.append(('Medianrörelse före entré',pct(m['early'])))
        lo,hi=sorted((sign*m['max_low'],sign*m['max_high']))
        interval=f"{lo:+.1f} till {hi:+.1f} %".replace('.',',')
        rows.extend([('Spridning för bästa rörelse',interval+' (P10–P90)'),
                     ('Från entré till stängning',f"bästa rörelse {pct(m['max'])} · slut {pct(m['close'])} · motrörelse {pct(-m['adverse'])} (medianer)"),
                     ('Entrépoäng',f"{a['priority']}/100 · tumregel, ej validerad"),
                     ('Historiska vändningar',f"{m['reversal']:.0f} % nådde 2 % i signalens riktning och stängde på noll eller sämre")])
    if a['reasons']:rows.append(('Att bevaka',' · '.join(a['reasons'])))
    return rows

def mixed_range(t,wait,cases):
    """Unsigned range only. It carries no evidence about direction."""
    values={}
    for c in cases:
        available=stamp(c.get('available_at'))
        published=stamp(c.get('published'))
        if not available or not published or not published<available<t['pub']:continue
        if c.get('segment')!=t['segment'] or c.get('phase')!=t['phase'] or not c.get('ticker'):continue
        m=(c.get('entries') or {}).get(str(wait)) or {}
        entry=stamp(m.get('entry'))
        if not entry or not published<=entry<available:continue
        if num(m.get('max')) and num(m.get('adverse')):
            values.setdefault((c['ticker'],entry.date()),max(m['max'],m['adverse']))
    if len(values)>=8 and len({key[0] for key in values})>=3:
        return dict(n=len(values),move=quantile([(x,1) for x in values.values()],.5),wait=wait)
