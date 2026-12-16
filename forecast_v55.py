"""5.5: historical terminal-return references, distinct from maximum excursions.
Local data only. No alert thresholds, no orders, no automatic model approval.
"""
from datetime import timedelta
from functools import lru_cache
from statistics import median
from evaluation_journal import stamp, number, TZ
from forecast_v50 import feature_snapshot, distance
from forecast_reference_v54 import family
from knowledge_bank_v52 import read

HORIZONS=(('30m','30 min'),('60m','60 min'),('120m','2 timmar'),('1d','1 dag'),('3d','3 dagar'),('5d','5 dagar'),('10d','10 dagar'),('20d','20 dagar'))
MIN_REFERENCE=5
MIN_SUMMARY=12

@lru_cache(maxsize=1)
def history():
    bank=read('knowledge_bank_v52.json',{})
    archive=read('knowledge_archive_v52.json',{})
    return bank,{e['id']:e for e in archive.get('events',[]) if e.get('id')}

def outcome(r,h,cutoff):
    o=(r.get('outcomes') or {}).get('60m' if h.endswith('m') else h) or {}
    intraday=h.endswith('m')
    available=stamp(o.get('end_120' if h=='120m' else 'end' if intraday else 'available_at'))
    anchor=stamp(r.get('at'))
    if not available or not anchor or not anchor<available<cutoff:return None
    if intraday:
        entry=stamp(o.get('entry_at'))
        if r.get('feature_status')!='observed_first_scan' or not entry or not anchor<entry<available:return None
        close=(o.get('close_returns') or {}).get(h[:-1])
        # Intraday returns are already in signal direction.
        sign=-1 if (r.get('features') or {}).get('direction')=='Negativ' else 1
        market=o.get('market_adjusted_close_60_pct') if h=='60m' else None
        return (sign*close,None,None,sign*market if number(market) else None,available) if number(close) else None
    if o.get('basis')!='adjusted_next_session_open':return None
    close,up,down,market=(o.get(k) for k in ('close_pct','max_up_pct','max_down_pct','market_adjusted_close_pct'))
    if not all(number(x) for x in (close,up,down,market)) or not down<=min(close,0)<=max(close,0)<=up:return None
    return close,up,down,market,available

def cohort(item,now,h,data=None):
    bank,by=history() if data is None else data
    pub=stamp(item.get('published'))
    direction=item.get('direction'); kind=family(item.get('news_type'))
    if not pub or pub>now or not kind or direction not in ('Positiv','Negativ') or item.get('publication_precision')!='exact':return None
    target=feature_snapshot(item); sign=1 if direction=='Positiv' else -1
    candidates=[]; broad=[]
    for r in bank.get('records',{}).values():
        t=stamp(r.get('published')); f=r.get('features') or {}; e=by.get(r.get('id'),{})
        if r.get('duplicate') or not r.get('company') or not t or t>=pub or r.get('publication_precision')!='exact':continue
        if (f.get('direction') or e.get('direction'))!=direction:continue
        y=outcome(r,h,pub)
        if not y:continue
        observed=r.get('feature_status')=='observed_first_scan' and number(f.get('score'))
        c=(r,t,y,f,observed)
        broad.append(c)
        if family(f.get('kind') or e.get('kind'))==kind:candidates.append(c)
    # Prefer genuinely observed, comparable scores/economics; archive cases
    # are only descriptive analogues, never treated as point-in-time training.
    near=[c for c in candidates if c[4] and number(target.get('score')) and abs(c[3]['score']-target['score'])<=10]
    def independent(pool):
        used={}; chosen=[]
        for c in sorted(pool,key=lambda c:c[1]):
            company=c[0]['company']
            if company in used and c[1]<=used[company]:continue
            used[company]=c[2][4];chosen.append(c)
        return chosen
    selected=independent(near)
    mode='Poängnära observerade nyheter'
    if len(selected)>=MIN_SUMMARY:
        selected=sorted(selected,key=lambda c:distance(target,c[3]))[:80]
    else:
        selected=independent(candidates)
        mode='Samma nyhetstyp och riktning (ej poängkalibrerad)'
    scope='same_type'
    if len(selected)<MIN_REFERENCE:
        # A broad directional reference is useful context, but not a forecast
        # of this particular catalyst. Never select it as the main target.
        same_company=independent([c for c in broad if c[0]['company']==item.get('company')])
        if len(same_company)>=MIN_REFERENCE:
            selected=same_company;mode='Samma bolag/riktning, olika nyhetstyper'
        else:
            selected=independent(broad);mode='Samma riktning, olika nyhetstyper'
            if len(selected)<MIN_SUMMARY or len({c[0]['company'] for c in selected})<5:return None
        scope='broad_reference'
    n=len(selected)
    if n<MIN_REFERENCE:return None
    closes=[c[2][0] for c in selected]; sorted_close=sorted(closes)
    markets=[c[2][3] for c in selected if number(c[2][3])]
    favorable=[(c[2][1] if sign>0 else c[2][2]) for c in selected if number(c[2][1]) and number(c[2][2])]
    adverse=[(c[2][2] if sign>0 else c[2][1]) for c in selected if number(c[2][1]) and number(c[2][2])]
    return dict(n=n,companies=len({c[0]['company'] for c in selected}),observed_n=sum(c[4] for c in selected),
        method=mode,scope=scope,median_close=median(closes),low=sorted_close[int((n-1)*.1)],high=sorted_close[int((n-1)*.9)],
        direction_rate=sum(sign*x>0 for x in closes)/n,hit2_rate=sum(sign*x>=2 for x in closes)/n,
        market_median=median(markets) if len(markets)==n else None,
        max_favorable=median(favorable) if favorable else None,adverse=median(adverse) if adverse else None,
        basis='Nästa 5-minutersöppning efter första upptäckt' if h.endswith('m') else 'Nästa handelsdags öppning',
        status='Bred referens · ej specifik prognos' if scope=='broad_reference' else 'Litet underlag · preliminär' if n<MIN_SUMMARY else 'Historisk jämförelse · ej validerad')

def forecast(item,now,data=None,reference_only=False):
    pub=stamp(item.get('published')); direction=item.get('direction')
    result=dict(version='5.5',at=now.isoformat(),direction=direction,horizons={},status='Otillräcklig jämförbar historik')
    hold=bool((item.get('risk_v49') or {}).get('forecast_hold'))
    if hold and not reference_only:
        result['status']='Avstår – hög risk';return result
    if not pub or pub>now or item.get('publication_precision')!='exact' or direction not in ('Positiv','Negativ'):
        result['status']='Ingen entydig riktning eller publiceringstid';return result
    for h,_ in HORIZONS:
        row=cohort(item,now,h,data)
        if row:result['horizons'][h]=row
    if result['horizons']:result['status']='Preliminär historik · ej validerad'
    if hold:result['status']='Avstår prognos – hög risk. Historisk referens enbart.'
    if reference_only:result['retrospective_reference']=True
    return result

@lru_cache(maxsize=1)
def bootstrap_references():
    return read('forecast_backfill_v55.json',{}).get('references',{})

def view(item,now):
    from news_presentation import pct
    obj=item.get('forecast_v55') or {}
    hold=bool((item.get('risk_v49') or {}).get('forecast_hold'))
    direction=item.get('direction')
    # Frozen first-scan evidence stays intact; later comparisons live separately.
    if not obj.get('horizons') or hold or obj.get('direction')!=direction:
        ref=item.get('forecast_backfill_v55') or bootstrap_references().get(str(item.get('id'))) or {}
        if ref.get('direction')==direction and ref.get('version')=='5.5':
            obj=ref
        else:
            try:obj=forecast(item,now,reference_only=True)
            except Exception:obj={'status':'Historik ej tillgänglig'}
    if hold:obj=dict(obj,status='Avstår prognos – hög risk. Historisk referens enbart.')
    rows=[]
    for h,label in HORIZONS:
        r=obj.get('horizons',{}).get(h)
        if not r:continue
        rows.append(dict(r,horizon=h,label=label,close_text=pct(r['median_close']),interval=pct(r['low'])+' / '+pct(r['high']),
                         market_text=pct(r['market_median']),max_text=pct(r['max_favorable']),adverse_text=pct(r['adverse']),
                         direction_text=f"{100*r['direction_rate']:.0f} %",hit2_text=f"{100*r['hit2_rate']:.0f} %"))
    sign=-1 if item.get('direction')=='Negativ' else 1
    # A descriptive horizon, not a statistically optimized holding-period recommendation.
    eligible=[r for r in rows if not hold and r.get('scope','same_type')=='same_type' and r['n']>=MIN_SUMMARY and r['companies']>=5 and r['direction_rate']>=.6 and sign*r['median_close']>0]
    best=max(eligible,key=lambda r:sign*r['median_close'],default=None)
    status=obj.get('status','Otillräcklig jämförbar historik')
    if not hold and rows and all(r.get('scope')=='broad_reference' for r in rows):status='Ingen specifik prognos – bred historisk referens'
    elif not hold and rows and best is None:status='Ingen tydligt stödd huvudhorisont'
    return dict(rows=rows,best=best,status=status,retrospective=bool(obj.get('retrospective_reference')))

def audit(bank,journal):
    """Prospective error on frozen first-scan references, same entrance basis."""
    result={}
    for h,_ in HORIZONS:
        errors=[];hits=[]
        for key,r in bank.get('records',{}).items():
            j=(journal.get('records') or {}).get(key,{})
            f=(j.get('first') or {}).get('forecast_v55') or {}
            p=(f.get('horizons') or {}).get(h,{})
            if r.get('duplicate') or p.get('scope')=='broad_reference' or f.get('retrospective_reference') or not number(p.get('median_close')) or f.get('direction')!=(r.get('features') or {}).get('direction'):continue
            at=stamp(f.get('at')); anchor=stamp(r.get('at'))
            if not at or not anchor or abs(at-anchor)>timedelta(minutes=5):continue
            o=(r.get('outcomes') or {}).get('60m' if h.endswith('m') else h,{})
            available=stamp(o.get('end_120' if h=='120m' else 'end' if h.endswith('m') else 'available_at'))
            if not available or available<=at:continue
            y=outcome(r,h,available+timedelta(seconds=1))
            if not y:continue
            if h.endswith('m') and stamp(o.get('entry_at'))<=at:continue
            errors.append(abs(p['median_close']-y[0]));hits.append((p['median_close']>0)==(y[0]>0))
        result[h]=dict(n=len(errors),mae=sum(errors)/len(errors) if errors else None,direction_accuracy=sum(hits)/len(hits) if hits else None)
    return result

def backfill_existing(state,now):
    count=0
    for entry in state.values():
        if entry.get('superseded_by'):continue
        item=entry.get('item') or {}
        pub=stamp(item.get('published'))
        if not pub or not timedelta(0)<=now-pub<=timedelta(hours=48):continue
        current=item.get('forecast_v55') or {}
        saved=item.get('forecast_backfill_v55') or {}
        direction=item.get('direction')
        hold=bool((item.get('risk_v49') or {}).get('forecast_hold'))
        if current.get('horizons') and current.get('direction')==direction and not hold:continue
        if saved.get('direction')==direction and saved.get('horizons'):continue
        try:item['forecast_backfill_v55']=forecast(item,now,reference_only=True)
        except Exception:continue
        count+=1
    return count
