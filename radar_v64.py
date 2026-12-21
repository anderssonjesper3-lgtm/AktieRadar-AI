"""6.4. Fixed experimental routing rules. No network or future prices."""
import re
from datetime import timedelta
from catalyst_v62 import DANGER, found
from guard_v62 import blocked
from segment_v58 import num, stamp, eligible, category, label

# Headline evidence plus confirmation in the article. Speculation is recorded only.
RULES = (
    ('Kommersiell drift',r'pilot.{0,50}(?:produktion|production|kommersiell drift)',r'live|calls|samtal|deployed|driftsatt|production|produktion',24),
    ('Första leverans',r'(?:first commercial (?:shipment|delivery)|första kommersiella leverans)',r'delivered|shipped|levererat|levererats',22),
    ('Tekniskt mål',r'(?:achieves?|meets?|uppnår|nått).{0,55}(?:performance targets|tekniska mål|prestandamål)',r'test|measured|mätning|verified|verifierat|validated',17),
    ('Studieresultat',r'positiv.{0,55}(?:studiedata|studieresultat|trial data|clinical results|final results|slutresultat)',r'patient|effektmått|endpoint|response|efficacy|respons|överlevnad|survival',22),
    ('Beviljat stöd',r'(?:granted|awarded|bevilja\w*).{0,65}(?:grant|subsidy|stöd|bidrag)',r'msek|meur|mnok|million|miljon|eur|sek',18),
    ('Stor kund',r'(?:order|avtal|contract|rollout).{0,70}(?:fortune (?:100|500)|global leader|världsledande)',r'signed|received|tecknat|erhållit|beställt',16),
)
UNCERTAIN=r'\b(?:plans?|intends?|proposed|expects?|seeks?|may|could|utreder|avser|planerar|ansöker|förväntas|kan komma|inte|not|failed|misses|denied|nekas|withdraws|delayed|försenad|förlust)\b'

def second_pass(i):
    title=i.get('title') or ''
    body=' '.join((i.get('article_text') or '').split()).removeprefix(title)[:2500]
    matches=[(name,bonus) for name,pattern,confirm,bonus in RULES
             if found(pattern,title) and found(confirm,body)]
    if not matches:
        if found(r'state (?:grant|investment)|statligt (?:stöd|investeringsbidrag)|government (?:support|grant)',title):
            i['watch64']='Möjligt statligt stöd'
        return
    if (i.get('direction') in ('Negativ','Blandad') or i.get('article_status')!='ok'
            or blocked(i) or found(UNCERTAIN,title) or found(DANGER,title+' '+body)
            or found(r'no longer|has not|inte uppnå|aldrig|not met|not achieved',body)):
        return
    if i.get('news_score') is None and i.get('news_type') in (None,'Ej klassificerad'):
        i.update(news_score=50,news_type=matches[0][0],direction='Positiv',
                 confidence='Medel',analysis_signal='AVVAKTA',basis64=True)
    if i.get('direction')=='Positiv':
        i['evidence64']=[k for k,_ in matches]
        i['bonus64']=max(v for _,v in matches)

def clamp(x):
    return max(0,min(100,round(x)))

def sent_decision(view):
    """Only confirmed positive 6.4 decisions, never the latest rescan."""
    r=(view or {}).get('radar64') or {}
    return r if r.get('route') in ('Stark','Explosiv') and num(r.get('score')) else {}


def current_score(item):
    return sent_decision(item).get('score',item.get('news_score'))


def assess(i,now,legacy=False):
    a=i.get('radar62') or {}
    risk=i.get('risk_v49') or {}
    level=risk.get('level')
    ctx=i.get('market_context') or {}
    daily=(ctx.get('research') or {}).get('daily_risk') or {}
    turnover=daily.get('median_turnover_sek')
    metrics=i.get('decision_metrics') or {}
    share=metrics.get('annual_revenue_pct')
    if not num(share):share=metrics.get('revenue_pct')
    title=i.get('title') or ''
    first=(i.get('forecast_v59') or {}).get('first60') or {}
    model=first.get('model') or {}
    total=(i.get('reaction_v57') or {}).get('total') or {}
    base=i.get('news_score')
    tags=dict(a.get('tags') or [])
    repeated=found(r'tidigare kommunicer|previously (?:announced|disclosed)',title)
    rally='Redan stark kursuppgång' in tags
    # Undo only overlapping, actually applied 4.3 components in the live calculation.
    # Preserve the original research score, other deductions and subsequent sector caps.
    applied=ctx.get('applied_adjustment')
    original=i.get('v43_news_only_score')
    if (num(base) and num(original) and num(applied) and applied<0 and base==original+applied
            and not i.get('sector_v46') and not i.get('report_v58') and not i.get('basis64')):
        overlap=(ctx.get('prior_deduction',0) if repeated else 0)+(ctx.get('run_deduction',0) if rally else 0)
        base+=min(-applied,overlap)
    notes=list(a.get('reasons') or [])
    pub=stamp(i.get('published'))
    if not a or not eligible(i) or i.get('publication_precision')!='exact' or not pub or not timedelta(0)<=now-pub<=timedelta(minutes=45):
        notes.append('Tid, segment eller analys saknas')
    if i.get('direction')!='Positiv' or not num(base) or base<50:notes.append('Ingen positiv grundsignal ≥50')
    if blocked(i):notes.append('Finansiering')
    if i.get('article_status')!='ok' or not i.get('article_text') or i.get('confidence') not in ('Medel','Hög'):
        notes.append('Ofullständig artikel')
    if risk.get('forecast_hold') or first.get('hold') or level in ('Hög','Mycket hög') or (i.get('reaction_v57') or {}).get('risk_reference'):
        notes.append('Riskspärr')
    if category(i)=='Order/avtal' and label(i) in ('Large Cap','OMXS30') and (not num(share) or share<1):
        notes.append('Liten eller okänd orderandel')
    # Calculate before clamping so the legacy cap cannot hide a prior deduction.
    bonus=i.get('bonus64',0)
    if 'Positiva studiedata' in tags:bonus=0
    # Second-pass events have no legacy catalyst points for a verified milestone.
    if bonus and i.get('basis64'):bonus+=20
    adjustments=sum(n for name,n in a.get('tags',[]) if name not in
                    ('Låg likviditet · högre risk','Redan stark kursuppgång'))
    burst=clamp((base or 0)*.6+adjustments+bonus+(8 if len(i.get('evidence64',[]))>1 else 0))
    economic=clamp((base or 0)+min(15,bonus/2)+(10 if num(share) and share>=5 else 0))
    penalties={}
    if repeated:
        penalties['Redan kommunicerad']=20
    if category(i)=='Order/avtal' and num(share) and share<1:penalties['Liten order']=15
    years=metrics.get('duration_years')
    if 'Liten order' not in penalties and num(years) and years>=2 and num(share) and share<2:penalties['Låg årseffekt']=10
    if rally:penalties['Tidigare kursrusning']=15
    if level not in ('Låg identifierad','Förhöjd','Hög','Mycket hög'):
        penalties['Riskunderlag saknas']=10
        notes.append('Riskunderlag saknas')
    sustained=total.get('sustained_rate')
    peak=total.get('potential')
    history=clamp(100*sustained) if num(sustained) else 40
    if burst<60 and num(peak) and 0<=peak<2:notes.append('Svag intradagspotential')
    if num(peak) and peak<2 and history<40:penalties['Svag historik']=15
    if total.get('scope') and 'bred' in total['scope'].lower():history=min(55,history)
    remaining=model.get('max')
    upside=clamp(25*remaining) if num(remaining) else 35
    reversal=model.get('reversal')
    stability=clamp(100-reversal) if num(reversal) else 40
    liquidity=(90 if turnover>=5e6 else 65 if turnover>=5e5 else 20) if num(turnover) else 35
    parts=[economic,history,burst,upside,stability,liquidity]
    score=clamp(sum(p*w for p,w in zip(parts,(.25,.20,.20,.15,.10,.10)))-sum(penalties.values()))
    entry=first.get('priority')
    entry_cost=sum(penalties.values())+(15 if liquidity==20 else 0)
    if num(entry):entry=clamp(entry-entry_cost)
    if notes:
        # Keep catalyst strength separate from trade eligibility.
        score=min(score,49)
        entry=None
    route='App'
    if not notes:
        if score>=70 and num(entry) and entry>=65 and num(remaining) and remaining>0 and liquidity>20:
            route='Stark'
        elif score>=50 and burst>=80 and (i.get('evidence64') or a.get('special') or category(i)=='Order/avtal' or base>=70):
            route='Explosiv'
        else:notes.append('Under gränsen för stark eller explosiv signal')
    return dict(version='6.4.1',entry_cost=entry_cost,score=score,entry=entry,burst=burst,route=route,legacy=legacy,
                reasons=list(dict.fromkeys(notes)),penalties=penalties,parts=parts,
                evidence=i.get('evidence64',[]),watch=i.get('watch64'),remaining=remaining)

def candidate(i,e,now,seen,key):
    if not e or any(e.get(k) for k in ('superseded_by','directional_alert_sent','pre_alert_sent','momentum_update_sent')):return False
    if any(prefix+key in seen for prefix in ('yellow:','direction:')):return False
    for t in (stamp(e.get('first_seen')),stamp(i.get('published'))):
        if not t or not timedelta(0)<=now-t<=timedelta(minutes=45):return False
    return (i.get('radar64') or {}).get('route') in ('Stark','Explosiv')
