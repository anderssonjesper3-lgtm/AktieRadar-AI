"""5.6 individual return estimates from point-in-time comparable event outcomes.

Research model, not an approved trading model. Use actual measured features;
missing data never become zeros or fabricated coefficients.
"""
from datetime import timedelta
from functools import lru_cache
from statistics import median,mean
import math
from evaluation_journal import stamp,number,TZ
from forecast_v50 import feature_snapshot
from forecast_v55 import HORIZONS,outcome
from forecast_reference_v54 import family
from knowledge_bank_v52 import read
from context_v43 import features as text_features

MIN_CASES=15
MIN_EFFECTIVE=10
SCALES={
 'score':15,'amount_revenue':25,'amount_cap':15,'market_cap_log':1.5,'turnover_log':1.5,
 'atr':5,'margin':.3,'ret1':5,'ret5':10,'ret20':20,'volume1':2,'risk':3,'financing':1,
 'novelty':1,'strategic':1,'commercial':1,'amount_log':1.5,'amount_turnover_log':1.5,
 'index_ret5':5,'reaction':4,'relative_volume':2
}
FLAGS=('record_order','expansion','recurring','previously_announced','monthly_billing','prompt_delivery','available','uncertain','guidance_down','financing_risk')
# Economic ratios and actual observed reaction matter more when comparable.
LABELS={'score':'nyhetspoäng','amount_revenue':'belopp/omsättning','amount_cap':'belopp/börsvärde','market_cap_log':'börsvärde','turnover_log':'likviditet','atr':'volatilitet','margin':'lönsamhet','ret1':'1d trend','ret5':'5d trend','ret20':'20d trend','volume1':'volym','risk':'riskprofil','financing':'finansiering','novelty':'nyhetsvärde','strategic':'strategiskt avtal','commercial':'kommersiella utsikter','amount_log':'nyhetsbelopp','amount_turnover_log':'belopp/normal omsättning på börsen','index_ret5':'indextrend','reaction':'kursreaktion','relative_volume':'relativ volym'}
IMPORTANT={'score','amount_revenue','amount_cap','amount_turnover_log','atr','reaction','relative_volume'}

def price_features(bars,pub):
    day=pub.astimezone(TZ).date().isoformat()
    # Knowledge prices: date,O,H,L,C,V; market-history fallback: date,H,L,C,V.
    valid=[]
    for b in bars or ():
        if len(b) not in (5,6) or b[0]>=day or not all(number(v) for v in b[1:]):continue
        hi,lo,close,volume=b[-4:]
        if not 0<lo<=close<=hi or volume<0:continue
        valid.append((b[0],hi,lo,close,volume))
    rows=sorted({b[0]:b for b in valid}.values())[-30:]
    if len(rows)<2 or (pub.astimezone(TZ).date()-stamp(rows[-1][0]+'T00:00:00+00:00').date()).days>8:return {}
    c=rows[-1][3];f={}
    for n in (1,5,20):
        if len(rows)>n:f['ret'+str(n)]=100*(c/rows[-1-n][3]-1)
    if len(rows)>=15:
        tr=[max(r[1]-r[2],abs(r[1]-p[3]),abs(r[2]-p[3])) for p,r in zip(rows[-15:],rows[-14:])]
        f['atr']=100*mean(tr)/c
        turn=median([r[3]*r[4] for r in rows[-20:]])
        if turn>0:f['turnover_log']=math.log10(turn)
        vol=median(r[4] for r in rows[-20:-1])
        if vol>0:f['volume1']=rows[-1][4]/vol
    return f

def enrich(f,company,kind,direction,amount,currency,flags,prices,ticker,pub):
    f=dict(f,company=company,kind=family(kind),direction=direction)
    price=price_features(prices.get(ticker,()),pub)
    f.update(price)
    ix=price_features(prices.get('^OMX',()),pub)
    if number(ix.get('ret5')):f['index_ret5']=ix['ret5']
    if number(amount) and amount>0 and currency:
        f['amount_log']=math.log10(amount);f['currency']=currency
        if currency=='SEK' and str(ticker or '').endswith('.ST') and number(price.get('turnover_log')):
            f['amount_turnover_log']=f['amount_log']-price['turnover_log']
    for k in FLAGS:
        if isinstance(flags.get(k),bool):f['flag_'+k]=float(flags[k])
    return f

def historical_features(r,e,prices,pub):
    observed=r.get('feature_status')=='observed_first_scan'
    f=dict(r.get('features') or {}) if observed else {}
    return enrich(f,r.get('company'),f.get('kind') or e.get('kind'),f.get('direction') or e.get('direction'),
                  e.get('amount'),e.get('currency'),e.get('features') or {},prices,r.get('ticker'),pub)

def current_features(item,prices,tickers,pub):
    f=feature_snapshot(item); m=item.get('decision_metrics') or {}; profile=item.get('company_profile') or {}
    ticker=profile.get('symbol')
    if ticker not in prices:ticker=tickers.get(item.get('company')) or ticker
    return enrich(f,item.get('company'),item.get('news_type'),item.get('direction'),m.get('amount'),m.get('currency'),
                  text_features(item),prices,ticker,pub)

def prepare(bank,archive,prices):
    by={e['id']:e for e in archive.get('events',[]) if e.get('id')}
    cases=[];tickers={}
    for r in bank.get('records',{}).values():
        if r.get('company') and r.get('ticker'):tickers[r['company']]=r['ticker']
        pub=stamp(r.get('published'))
        if not pub or r.get('duplicate') or r.get('publication_precision')!='exact' or not r.get('company'):continue
        e=by.get(r.get('id'),{})
        f=historical_features(r,e,prices,pub)
        if f['direction'] not in ('Positiv','Negativ') or not f.get('kind'):continue
        cases.append(dict(record=r,pub=pub,features=f,observations=e.get('observations') or []))
    return dict(cases=cases,prices=prices,tickers=tickers)

@lru_cache(maxsize=1)
def inputs():
    bank=read('knowledge_bank_v52.json',{});archive=read('knowledge_archive_v52.json',{})
    prices=read('knowledge_prices_v52.json',{}).get('prices',{})
    if not prices:prices=read('market_history.json',{}).get('daily_ohlcv',{})
    data=prepare(bank,archive,prices)
    from news_scanner import load_config
    for c in load_config().get('companies',[]):
        if c.get('name') and c.get('ticker') and c.get('segment_verified'):
            data['tickers'].setdefault(c['name'],str(c['ticker']).replace(' ','-')+'.ST')
    return data

def compare(a,b):
    # Missing feature values are excluded, with an explicit overlap penalty.
    parts=[];matched=[]
    for k,scale in SCALES.items():
        if k=='amount_log' and a.get('currency')!=b.get('currency'):continue
        if number(a.get(k)) and number(b.get(k)):
            weight=2 if k in IMPORTANT else 1
            parts.append((weight,min(4,abs(a[k]-b[k])/scale)))
            matched.append(k)
    for k in FLAGS:
        k='flag_'+k
        if number(a.get(k)) and number(b.get(k)):
            parts.append((.3,abs(a[k]-b[k])));matched.append(k)
    if not matched:return None
    d=sum(w*x for w,x in parts)/sum(w for w,x in parts)
    # Different catalyst types are allowed only as a down-weighted fallback.
    d+=0 if a['kind']==b['kind'] else 1.8
    if a.get('company')==b.get('company'):d-=.3
    d+=.4*max(0,5-len([k for k in matched if not k.startswith('flag_')]))/5
    return max(0,d),matched

def valid_observation(obs,pub,now):
    if not obs or obs.get('status','OK')!='OK' or obs.get('baseline_type')!='publication':return None
    end,checked=stamp(obs.get('bar_end')),stamp(obs.get('checked_at'))
    if not end or not checked or not pub<=end<=checked<=now or checked-end>timedelta(minutes=30):return None
    if not number(obs.get('change_pct')) or not number(obs.get('relative_volume')) or obs['relative_volume']<0:return None
    if checked.astimezone(TZ).date()!=pub.astimezone(TZ).date():return None
    return dict(reaction=obs['change_pct'],relative_volume=obs['relative_volume'],elapsed=(checked-pub).total_seconds()/60,quote_asof=end.isoformat())

def historical_observation(case,target):
    pub=case['pub'];r=case['record']; anchor=stamp(r.get('at'))
    found=[]
    for o in case['observations']:
        checked=stamp(o.get('checked_at'))
        if not checked or not anchor or checked<anchor:continue
        sample=valid_observation(o,pub,checked)
        if sample and abs(sample['elapsed']-target['elapsed'])<=90:found.append(sample)
    return min(found,key=lambda o:abs(o['elapsed']-target['elapsed']),default=None)

def quantile(values,weights,q):
    pairs=sorted(zip(values,weights))
    target=q*sum(weights);total=0
    for v,w in pairs:
        total+=w
        if total>=target:return v
    return pairs[-1][0]

def estimate(f,cutoff,h,data,obs=None):
    if obs and h.endswith('m'):return None # the existing validated update model handles intraday
    pool=[]
    for case in data['cases']:
        if case['pub']>=cutoff or case['features']['direction']!=f['direction']:continue
        y=outcome(case['record'],h,cutoff)
        if not y:continue
        historical=case['features']
        target=f
        if obs:
            sample=historical_observation(case,obs)
            if not sample:continue
            historical=dict(historical,**sample);target=dict(f,**obs)
        comparison=compare(target,historical)
        if not comparison:continue
        d,keys=comparison
        # The first eligible event per company/overlapping window is independent.
        pool.append((case,y,d,keys))
    unique=[];until={}
    for c in sorted(pool,key=lambda c:c[0]['pub']):
        company=c[0]['record']['company']
        if company in until and c[0]['pub']<=until[company]:continue
        until[company]=c[1][4];unique.append(c)
    if len(unique)<MIN_CASES:return None
    # Compare the same direction, prioritize closest catalyst/asset characteristics.
    selected=sorted(unique,key=lambda c:c[2])[:80]
    weights=[math.exp(-c[2])*2**(-max(0,(cutoff-c[0]['pub']).days)/365) for c in selected]
    effective=sum(weights)**2/sum(w*w for w in weights)
    if effective<MIN_EFFECTIVE or len({c[0]['record']['company'] for c in selected})<4:return None
    # Avoid a synthetic individual estimate supported only by generic text flags.
    coverage={k:sum(w for c,w in zip(selected,weights) if k in c[3])/sum(weights) for k in SCALES}
    used=[k for k,v in coverage.items() if v>=.2]
    if len(used)<2:return None
    closes=[c[1][0] for c in selected]; lo=quantile(closes,weights,.1);hi=quantile(closes,weights,.9)
    # Robust weighted expected return (tail-winsorized, signed in actual stock direction).
    mid=sum(min(hi,max(lo,x))*w for x,w in zip(closes,weights))/sum(weights)
    sign=1 if f['direction']=='Positiv' else -1
    same=[c for c in unique if c[0]['features']['kind']==f['kind']]
    baseline=median([c[1][0] for c in (same if len(same)>=5 else unique)])
    markets=[(c[1][3],w) for c,w in zip(selected,weights) if number(c[1][3])]
    market_adjusted=sum(x*w for x,w in markets)/sum(w for _,w in markets) if markets else None
    same_n=sum(c[0]['features']['kind']==f['kind'] for c in selected)
    return dict(expected=mid,low=lo,high=hi,n=len(selected),effective_n=round(effective,1),same_type_n=same_n,quality='Svagt katalysatorunderlag' if same_n<5 else 'Preliminärt modellunderlag',
        direction_rate=sum(w for x,w in zip(closes,weights) if sign*x>0)/sum(weights),
        hit2_rate=sum(w for x,w in zip(closes,weights) if sign*x>=2)/sum(weights),
        features_used=used,feature_coverage={k:round(coverage[k],2) for k in used},
        baseline=baseline,market_adjusted=market_adjusted,phase='momentum' if obs else 'initial',
        basis='Nästa 5-minutersstapel efter upptäckt' if h.endswith('m') else 'Nästa handelsdags öppning',
        evidence='Historiskt rekonstruerade jämförelser · ej godkänd liveprognos')

def forecast(item,now,obs=None,data=None,retrospective=False):
    pub=stamp(item.get('published')); direction=item.get('direction')
    result=dict(version='5.6',at=now.isoformat(),direction=direction,horizons={},status='Otillräckligt individuellt modellunderlag',retrospective=retrospective)
    if (item.get('risk_v49') or {}).get('forecast_hold'):
        result['status']='Avstår individuell prognos – hög risk';return result
    if not pub or pub>now or item.get('publication_precision')!='exact' or direction not in ('Positiv','Negativ') or not item.get('news_type'):
        result['status']='Ingen entydig riktning/nyhetstid';return result
    data=inputs() if data is None else data
    f=current_features(item,data['prices'],data['tickers'],pub)
    sample=valid_observation(obs,pub,now)
    # Delayed observation is not used as a new price/entry anchor. Only update
    # daily forecast before its next-session entry and with matched history.
    for h,_ in HORIZONS:
        p=estimate(f,pub,h,data,sample) if sample else None
        if p is None:p=estimate(f,pub,h,data)
        if p:result['horizons'][h]=p
    if result['horizons']:result['status']='Individuell modelluppskattning · preliminär'
    if obs and not sample:result['momentum_status']='Momentum saknar jämförbar verifierad observation – ingen prognosjustering'
    if sample:
        result['quote_asof']=sample['quote_asof']
        result['momentum_status']='Momentum invägt i jämförbara horisonter' if any(r['phase']=='momentum' for r in result['horizons'].values()) else 'Momentum observerat – för lite jämförbar historik för omräkning'
    return result

def view(item,now,observation=None):
    from news_presentation import pct
    if (item.get('risk_v49') or {}).get('forecast_hold'):return dict(rows=[],main=None,status='Avstår individuell prognos – hög risk',momentum_status=None)
    direction=item.get('direction')
    obj=item.get('forecast_v56') or {}
    update=item.get('forecast_update_v56') or {}
    if not obj or obj.get('direction')!=direction:
        try:obj=forecast(item,now,retrospective=True)
        except Exception:obj={}
    if update.get('direction')==direction:
        # Keep frozen initial figures unless a genuinely matched momentum model
        # can update that horizon. Never silently replace the original prior.
        merged=dict(obj.get('horizons',{}))
        for h,p in update.get('horizons',{}).items():
            if p.get('phase')=='momentum':merged[h]=p
        obj=dict(obj,horizons=merged,momentum_status=update.get('momentum_status'),quote_asof=update.get('quote_asof'))
    rows=[]
    for h,label in HORIZONS:
        p=obj.get('horizons',{}).get(h)
        if not p or not number(p.get('expected')):continue
        rows.append(dict(p,horizon=h,label=label,value=pct(p['expected']),interval=pct(p['low'])+' / '+pct(p['high']),
                         market_text=pct(p['market_adjusted']),used_text=', '.join(LABELS.get(k,k) for k in p['features_used']),probability=f"{100*p['direction_rate']:.0f} %"))
    # Fixed practical preference, without cherry-picking the largest return.
    main=next((r for h in ('3d','1d','5d','60m','30m','120m','10d','20d') for r in rows if r['horizon']==h),None)
    conflict=bool(main and ((main['expected']<0 and direction=='Positiv') or (main['expected']>0 and direction=='Negativ')))
    return dict(rows=rows,main=main,status=obj.get('status','Individuellt modellunderlag saknas'),momentum_status=obj.get('momentum_status'),retrospective=bool(obj.get('retrospective')),conflict=conflict,quote_asof=obj.get('quote_asof'))

def replay(data,now):
    """Fixed chronological replay, research only. Never promotes a model."""
    result={}
    for h,_ in HORIZONS:
        available=[]
        for c in data['cases']:
            y=outcome(c['record'],h,now)
            if y:available.append((c,y))
        available.sort(key=lambda c:c[0]['pub'])
        # Latest chronological quarter, capped for daily scheduled execution.
        holdout=available[int(len(available)*.75):][-60:]
        errors=[];bench=[];correct=[];seen=set()
        for c,y in holdout:
            key=(c['record']['company'],c['pub'].astimezone(TZ).date())
            if key in seen:continue
            seen.add(key)
            p=estimate(c['features'],c['pub'],h,data)
            if not p:continue
            errors.append(abs(p['expected']-y[0]));bench.append(abs(p['baseline']-y[0]));correct.append((p['expected']>0)==(y[0]>0))
        result[h]=dict(n=len(errors),mae=mean(errors) if errors else None,baseline_mae=mean(bench) if bench else None,direction_accuracy=mean(correct) if correct else None,status='Rekonstruerat framåttest – inte livevalidering')
    return result

def audit(bank,journal,now):
    result={}
    for h,_ in HORIZONS:
        errors=[];correct=[]
        for k,r in bank.get('records',{}).items():
            first=(journal.get('records',{}).get(k,{}).get('first') or {})
            f=first.get('forecast_v56') or {};p=(f.get('horizons') or {}).get(h,{})
            at=stamp(f.get('at')); anchor=stamp(r.get('at'))
            if r.get('duplicate') or f.get('retrospective') or not at or not anchor or abs(at-anchor)>timedelta(minutes=5) or not number(p.get('expected')):continue
            if f.get('direction')!=(r.get('features') or {}).get('direction'):continue
            y=outcome(r,h,now)
            if not y or y[4]<=at:continue
            if h.endswith('m'):
                entry=stamp((r.get('outcomes') or {}).get('60m',{}).get('entry_at'))
                if not entry or entry<=at:continue
            errors.append(abs(p['expected']-y[0]));correct.append((p['expected']>0)==(y[0]>0))
        result[h]=dict(n=len(errors),mae=mean(errors) if errors else None,direction_accuracy=mean(correct) if errors else None)
    return result

def backfill_existing(state,now):
    count=0
    for entry in state.values():
        if entry.get('superseded_by'):continue
        item=entry.get('item') or {};pub=stamp(item.get('published'))
        if not pub or not timedelta(0)<=now-pub<=timedelta(hours=48):continue
        if item.get('forecast_v56') and item['forecast_v56'].get('direction')==item.get('direction'):continue
        try:item['forecast_v56']=forecast(item,now,retrospective=True)
        except Exception:continue
        count+=1
    return count
