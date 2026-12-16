"""4.8 shadow forecast: empirical directional excursion, not a buy signal."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math
import statistics

TZ = ZoneInfo('Europe/Stockholm')
VERSION = '4.9'
MIN_EVENTS = 8

def stamp(v):
    try:
        d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError):
        return None

def finite(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def positive(v):
    return finite(v) and v>0

def quantile(values,q):
    a=sorted(values)
    i=(len(a)-1)*q
    lo=int(i)
    return a[lo]+(a[min(lo+1,len(a)-1)]-a[lo])*(i-lo)

def excursion(observations, publication, cutoff, sign):
    # All signed outcomes, including losers; no selection on realised gains.
    bars={}
    for o in observations:
        t=stamp(o.get('bar_end'))
        checked=stamp(o.get('checked_at'))
        if (t and checked and publication<t<=checked<cutoff
            and o.get('baseline_type')=='publication'
            and finite(o.get('change_pct')) and positive(o.get('relative_volume'))):
            bars[t]=sign*o['change_pct']
    ts=sorted(bars)
    if len(ts)<4 or not timedelta(minutes=40)<=ts[-1]-ts[0]<=timedelta(minutes=100):
        return None
    return max(bars.values()),min(bars.values())

def forecast(item,ticker,history,cache):
    pub=stamp(item.get('published'))
    side=item.get('direction')
    sign={'Positiv':1,'Negativ':-1}.get(side)
    out=dict(version=VERSION,status='Otillräckligt underlag',side=side,n=0,
             horizon='Observerade staplar under cirka första 20–80 handelsminuterna',scenarios={})
    if not pub or item.get('publication_precision')!='exact' or not sign:
        return out
    # Comparable type + direction, newest 90 days; one observation per company/day.
    groups={}
    for row in sorted(history,key=lambda r:str(r.get('published',''))):
        t=stamp(row.get('published')); seen=stamp(row.get('first_seen'))
        if (not t or not seen or not timedelta(0)<pub-t<=timedelta(days=90)
            or seen>=pub or row.get('history_only') or row.get('kind')!=item.get('news_type')
            or row.get('direction')!=side or not row.get('company')):
            continue
        x=excursion(row.get('observations',[]),t,pub,sign)
        if x is None:continue
        groups.setdefault((row['company'],t.astimezone(TZ).date()),x)
    own=[x for (company,_),x in groups.items() if company==item.get('company')]
    pool=own if len(own)>=MIN_EVENTS else list(groups.values())
    out['n']=len(pool)
    if len(pool)>=MIN_EVENTS:
        peaks=[x[0] for x in pool]
        out.update(status='Historiska scenarier – ej validerad prognos',
                   method='empirical',cohort='Samma bolag och nyhetstyp' if pool is own else 'Alla bolag, samma nyhetstyp och riktning',
                   scenarios={k:round(quantile(peaks,q),2) for k,q in [('low',.25),('mid',.5),('high',.75)]},
                   median_adverse_pct=round(statistics.median(x[1] for x in pool),2),
                   historical_hit_2pct_count=sum(v>=2 for v in peaks))
    if (item.get('risk_v49') or {}).get('forecast_hold'):
        out.update(status='Prognos avstår – hög identifierad risk',method='risk_hold',scenarios={})
        out.pop('historical_hit_2pct_count',None)
        out.pop('median_adverse_pct',None)
    if sign<0:
        out['scenarios']={k:min(v,99.0) for k,v in out['scenarios'].items()}
    # A raw previous close is a provisional reference only for same-day pre-open news.
    local=pub.astimezone(TZ)
    day=local.date().isoformat()
    raw=cache.get('raw_prices',{})
    sessions=sorted({d for rows in raw.values() for d,v in rows if d<day and positive(v)})
    values=sorted((d,v) for d,v in raw.get(ticker,[]) if d<day and positive(v))
    if local.weekday()<5 and local.hour<9 and values and sessions and values[-1][0]==sessions[-1] and (local.date()-datetime.fromisoformat(values[-1][0]).date()).days<=4:
        out.update(reference=values[-1][1],reference_date=values[-1][0],reference_type='Föregående ojusterade stängning (preliminär)')
    return out

def view(item,observation=None,manual_price=None,manual_reference=None):
    f=item.get('potential_v48') or {}
    sign={'Positiv':1,'Negativ':-1}.get(f.get('side'))
    out=dict(f)
    # Old saved ATR scenarios are not directional return forecasts.
    if f.get('method')=='atr_sensitivity':
        out.update(scenarios={},status='Otillräcklig prognoshistorik',method='insufficient')
        return out
    if not sign or not f.get('scenarios'):
        return out
    obs=observation or {}
    ref=f.get('reference')
    price=None
    if obs.get('status')=='OK' and obs.get('baseline_type')=='publication' and positive(obs.get('baseline_close')) and positive(obs.get('close')) and stamp(obs.get('bar_end')):
        ref=obs['baseline_close']; price=obs['close']
        out.update(reference_type='Ojusterad stapel före publicering',price_time=obs['bar_end'],price_source='Fördröjd stapel')
        if positive(obs.get('opening_price')):
            out['opening_gap_pct']=round(100*(obs['opening_price']/ref-1),2)
    if positive(manual_reference) and positive(manual_price):
        ref=manual_reference
        out.update(reference_type='Manuell referenskurs')
    if positive(manual_price):
        price=manual_price
        out.update(price_source='Manuell kurs',price_time=None)
    out.update(reference=ref,price=price)
    if not positive(ref):return out
    targets={k:ref*(1+sign*v/100) for k,v in f['scenarios'].items()}
    if not all(positive(v) for v in targets.values()):return out
    out['targets']={k:round(v,6) for k,v in targets.items()}
    out['threshold_2pct']=round(targets['mid']/(1+sign*.02),6) if positive(targets.get('mid')) else None
    if positive(price):
        out['realised_pct']=round(100*(price/ref-1),2)
        out['remaining']={k:round(sign*100*(v/price-1),2) for k,v in targets.items()}
    return out

def lines(item,observation=None,manual_price=None,manual_reference=None):
    v=view(item,observation,manual_price,manual_reference)
    if not v.get('scenarios'):return ['Kurspotential 4.8: otillräckligt underlag.']
    direction='uppgång' if v.get('side')=='Positiv' else 'nedgång'
    result=['KURSPOTENTIAL 4.8 · '+v.get('status','Scenario'),
            'Riktning: '+direction+' · '+v.get('cohort','')+' · n='+str(v.get('n',0)),
            'Total potential i riktningen (låg / mitt / hög): '+' / '.join(f'{v["scenarios"][k]:+.1f} %' for k in ('low','mid','high'))]
    result+=['Horisont: '+v.get('horizon','')]
    if finite(v.get('median_adverse_pct')):result+=[f'Historisk median av svagaste observerade rörelse i riktningen: {v["median_adverse_pct"]:+.1f} %']
    if v.get('targets'):
        result+=['Referens: '+f'{v["reference"]:.4g} kr'+' · '+v.get('reference_type',''),
                 'Scenarionivåer: '+' / '.join(f'{v["targets"][k]:.4g} kr' for k in ('low','mid','high'))]
        if v.get('threshold_2pct') is not None:
            result+=['Mittscenario: minst 2 % kvar vid kurs '+('högst ' if direction=='uppgång' else 'minst ')+f'{v["threshold_2pct"]:.4g} kr']
    if 'opening_gap_pct' in v:result+=[f'Öppningsgap: {v["opening_gap_pct"]:+.1f} %']
    if 'remaining' in v:
        result+=[f'Redan rörelse: {v["realised_pct"]:+.1f} % · kurs {v["price"]:.4g} kr · '+v['price_source']+' '+str(v.get('price_time') or ''),
                 'Kvar i riktningen: '+' / '.join(f'{v["remaining"][k]:+.1f} %' for k in ('low','mid','high'))]
    else:result+=['Kvarvarande potential: inväntar verifierad referens och kurs.']
    result+=['Scenario, ej kursmål eller köporder. Spread/courtage ej medräknat.']
    return result

def latest_observation(entry):
    valid=[o for o in (entry.get('observations') or {}).values() if o.get('status')=='OK' and stamp(o.get('bar_end'))]
    return max(valid,key=lambda o:stamp(o['bar_end'])) if valid else None
