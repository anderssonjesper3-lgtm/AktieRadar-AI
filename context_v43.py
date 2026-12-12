"""Independent, experimental decision context. Never changes alert eligibility."""
import math, re, statistics
from datetime import timedelta, date
from market_context import stamp, positive, converted, fx_snapshot, TZ

def finite(v):
    return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v)

def event_text(item):
    title=item.get('title','')
    body=item.get('article_text') or ''
    body=re.split(r'\b(?:Om bolaget|Om Acconeer|Om PowerCell|About the company|About Acconeer|About PowerCell|För ytterligare information|For further information)\b',body,maxsplit=1,flags=re.I)[0]
    return (title+' '+body[:3500]).casefold()

def features(item):
    text=event_text(item)
    title=item.get('title','').casefold()
    return dict(
        record_order=bool(re.search(r'största (?:enskilda )?order.{0,50}(?:historia|någonsin)|largest (?:single )?order.{0,50}(?:history|ever)|rekordorder|record order',text)),
        expansion=bool(re.search(r'ytterligare (?:två|tre|\d+) (?:fartyg|system|anläggningar)|(?:two|three|\d+) additional (?:vessels|systems|sites)|broader fleet deployment|growing programme|växande fartygsprogram|utökar.{0,50}(?:produktion|kapacitet)|expands.{0,50}(?:production|capacity)',text)),
        recurring=bool(re.search(r'uppföljande (?:avtal|order)|följdorder|follow.on (?:order|contract)|repeat order|befintlig(?:a)? (?:kund|försvarskund)|existing (?:customer|defence customer)|tidigare.{0,40}order|order.{0,80}(?:i november|in november)',text)),
        previously_announced=bool(re.search(r'som tidigare kommunicerats|as previously announced|previously communicated intention|offentliggjorde.{0,100}att avtal hade ingåtts|previously announced.{0,100}agreement',text)),
        monthly_billing=bool(re.search(r'månadsvis fakturering|fakturering.{0,50}månadsvis|invoic(?:ing|ed).{0,80}monthly|monthly invoicing|monthly billing',text)),
        prompt_delivery=bool(re.search(r'leverans.{0,45}(?:omgående|omedelbart)|deliver(?:y|ies).{0,55}(?:immediately|start now)',text)),
        available=bool(re.search(r'finns tillgänglig|finns att köpa|available (?:from|today|now)|now available',text)),
        uncertain=bool(re.search(r'\b(?:pilotprojekt|pilot program|prototype|prototyp|avsiktsförklaring|letter of intent|non.binding|icke.bindande|no guaranteed volume|utan garanterad volym)\b',title+' '+text[:1300])),
        guidance_down=bool(re.search(r'vinstvarning|profit warning|sänker.{0,35}prognos|lowers? (?:its )?guidance|withdraws guidance|reviderar.{0,45}omsättningsmål',text)),
        financing_risk=bool(re.search(r'akut likviditetsbrist|going concern|fortsatt drift|severe liquidity constraints|ansträngd likviditet',text)),
    )

def daily_risk(rows, pub):
    # Adjusted daily OHLC and reported volume; turnover is a proxy, not actual traded value.
    day=pub.astimezone(TZ).date().isoformat()
    valid=sorted({r[0]:r for r in rows if len(r)==5 and r[0]<day and all(positive(v) for v in r[1:4]) and finite(r[4]) and r[4]>=0 and r[1]>=r[2]}.values())
    if len(valid)<15 or (pub.astimezone(TZ).date()-date.fromisoformat(valid[-1][0])).days>7:return {}
    sample=valid[-21:]
    tr=[max(r[1]-r[2],abs(r[1]-p[3]),abs(r[2]-p[3])) for p,r in zip(sample,sample[1:])]
    values=[r[3]*r[4] for r in sample[-20:]]
    return dict(asof=sample[-1][0],sessions=len(values),atr14_pct=round(100*statistics.mean(tr[-14:])/sample[-1][3],2),
                median_turnover_sek=round(statistics.median(values)),zero_volume_days=sum(v==0 for v in values))

def expectation_indicator(rows,pub,side):
    """Compare last five completed sessions with the preceding 20.
    No same-day data, no assertion about information leakage."""
    day=pub.astimezone(TZ).date().isoformat()
    valid=sorted({r[0]:r for r in rows if len(r)==5 and r[0]<day and positive(r[3]) and finite(r[4]) and r[4]>=0}.values())
    if len(valid)<26 or (pub.astimezone(TZ).date()-date.fromisoformat(valid[-1][0])).days>7:
        return {'label':'Otillräcklig historik'}
    baseline=valid[-25:-5]
    recent=valid[-5:]
    median=statistics.median(r[4] for r in baseline)
    if not positive(median) or sum(r[4]>0 for r in baseline)<16:
        return {'label':'Otillräcklig likviditet/historik'}
    one=recent[-1][4]/median
    five=statistics.mean(r[4] for r in recent)/median
    ret1=100*(recent[-1][3]/recent[-2][3]-1)
    ret5=100*(recent[-1][3]/baseline[-1][3]-1)
    old_returns=[abs(100*(r[3]/p[3]-1)) for p,r in zip(valid[-26:-6],baseline)]
    normal=statistics.median(old_returns)
    sign=1 if side=='Positiv' else -1 if side=='Negativ' else 0
    unusual_price=bool(sign and (sign*ret1>=max(5,3*normal) or sign*ret5>=max(12,5*normal)))
    unusual_volume=one>=2.5 or five>=2
    label='Ingen tydlig avvikelse'
    if unusual_price and unusual_volume:label='Förhöjd förväntansrisk'
    elif unusual_price:label='Ovanlig kursrörelse i nyhetens riktning'
    elif unusual_volume:label='Ovanligt hög handelsvolym'
    return dict(label=label,asof=recent[-1][0],volume_1d_ratio=round(one,2),volume_5d_ratio=round(five,2),
        return_1d=round(ret1,2),return_5d=round(ret5,2),normal_daily_abs_return=round(normal,2),
        unusual_price=unusual_price,unusual_volume=unusual_volume,baseline_sessions=20,
        method='Testhypotes: 5 avslutade dagar mot föregående 20. Inte belägg för informationsläckage.')

def reaction_profile(prior,pub,side):
    # Only consistent, traded observations measured against the publication baseline.
    samples=[]
    sign=1 if side=='Positiv' else -1
    for row in prior:
        if row.get('direction')!=side:continue
        obs=[]
        for o in row.get('observations',[]):
            end,checked=stamp(o.get('bar_end')),stamp(o.get('checked_at'))
            if not end or not checked or end>=pub or checked>=pub or o.get('baseline_type')!='publication' or not positive(o.get('relative_volume')) or not finite(o.get('change_pct')):continue
            obs.append((end,sign*o['change_pct']))
        obs=sorted(dict(obs).items())
        if len(obs)<3 or (obs[-1][0]-obs[0][0])<timedelta(minutes=30) or (obs[-1][0]-obs[0][0])>timedelta(minutes=100):continue
        peak=max(v for _,v in obs)
        if peak<2:continue
        samples.append((peak,obs[-1][1],max(0,min(1,obs[-1][1]/peak))))
    result=dict(n=len(samples),label='Otillräcklig historik')
    if samples:
        result.update(median_retention_pct=round(100*statistics.median(s[2] for s in samples),1),
                      median_peak_pct=round(statistics.median(s[0] for s in samples),2),
                      median_last_pct=round(statistics.median(s[1] for s in samples),2))
    if len(samples)>=3:
        result['label']='Ofta avtagande' if result['median_retention_pct']<50 else 'Ofta uthållig' if result['median_retention_pct']>=75 else 'Blandad'
    return result

def analyze(item, prior, similar, ticker, cache, pub):
    f=features(item)
    metrics=item.get('decision_metrics') or {}
    rates=fx_snapshot(pub,cache)
    amount=metrics.get('amount'); currency=metrics.get('currency')
    current=converted(amount,currency,'SEK',rates) if positive(amount) and currency else None
    comparable=[]
    for row in similar:
        if row.get('kind')!='Order' or not positive(row.get('amount')) or not row.get('currency'):continue
        # Compare nominal values using the same as-of FX rates.
        value=converted(row['amount'],row['currency'],'SEK',rates)
        if positive(value):comparable.append((row,value))
    acceleration={}
    if current and comparable:
        previous,v=comparable[0]
        acceleration=dict(previous_title=previous['title'],previous_date=previous['published'][:10],
            previous_amount_sek=round(v),current_amount_sek=round(current),change_pct=round(100*(current/v-1),1),
            comparable_count=len(comparable))
    recent=[r for r in prior if r.get('direction')==item.get('direction') and r.get('kind') in ('Order','Produktlansering','Kommersiell produktlansering','Rapport – förbättrat resultat','Kommersiell milstolpe') and pub-stamp(r['published'])<=timedelta(days=3)]
    novelty='Ej fastställt'
    if f['previously_announced']:novelty='Tidigare aviserat'
    elif f['record_order']:novelty='Rekordorder enligt bolaget'
    elif f['expansion'] or acceleration.get('change_pct',0)>=25:novelty='Tecken på affärsacceleration'
    elif acceleration.get('change_pct',0)<=-20:novelty='Mindre än föregående jämförbara order'
    elif f['recurring']:novelty='Återkommande affär'
    elif f['available'] and not f['uncertain']:novelty='Kommersiell lansering'
    elif f['uncertain']:novelty='Tidigt eller villkorat besked'
    profile=item.get('company_profile') or {}
    health={}
    for k in ('operatingMargins','totalCash','totalDebt'):
        if finite(profile.get(k)):health[k]=profile[k]
    health['prior_risk_titles']=[r['title'] for r in prior if (r.get('features') or {}).get('guidance_down') or (r.get('features') or {}).get('financing_risk')][:3]
    cash_timing='Ej fastställt'
    if f['monthly_billing']:cash_timing='Månadsvis fakturering angiven'
    elif f['prompt_delivery']:cash_timing='Omgående leverans angiven'
    elif positive(metrics.get('duration_years')):cash_timing='Flerårigt avtal; intäktsfördelning osäker'
    return dict(novelty=novelty,features=f,acceleration=acceleration,
                related_3d_count=len(recent),related_3d=[r['title'] for r in recent[:3]],
                cash_timing=cash_timing,health=health,
                daily_risk=daily_risk(cache.get('daily_ohlcv',{}).get(ticker,[]),pub),
                expectation=expectation_indicator(cache.get('daily_ohlcv',{}).get(ticker,[]),pub,item.get('direction')),
                reaction=reaction_profile(prior,pub,item.get('direction')))
