"""Transparent risk overlay. Thresholds are hypotheses, not fitted probabilities."""
from datetime import timedelta
import re
from potential_v48 import stamp,finite,positive

FINANCE=re.compile(r'företrädesemission|rights issue|rights offering|nyemission|directed share issue|riktad emission|emission av aktier',re.I)
END=re.compile(r'(?:utfall(?:et)? (?:i|av)|result(?:s)? of|outcome of|completed|slutförd|avbryter|cancelled|withdraws|återkallar)',re.I)
START=re.compile(r'teckningsperiod|subscription period|sista teckningsdag|last day (?:of|for) subscription|beslutar|resolved|avser att genomföra|intends to carry out|villkor|terms|föreslår|proposes|inleder|commences|prospekt|prospectus|informationsmemorandum|memorandum',re.I)

def financing_context(item,history):
    pub=stamp(item.get('published'))
    if not pub:return {}
    prior=[]
    for row in history:
        t=stamp(row.get('published')); seen=stamp(row.get('first_seen'))
        if (row.get('company')!=item.get('company') or not t or not seen or not timedelta(0)<pub-t<=timedelta(days=45) or seen>=pub):continue
        title=str(row.get('title') or '')
        if FINANCE.search(title):
            prior.append((t,row,title))
    for t,row,title in sorted(prior,key=lambda a:a[0],reverse=True):
        if END.search(title):
            return dict(status='Nyligt utfalls-/avslutsbesked; villkor ej verifierade',title=title,url=row.get('url'),date=t.date().isoformat(),unresolved=False)
        if START.search(title):
            return dict(status='Möjligt pågående emissionsförlopp – kontrollera villkor',title=title,url=row.get('url'),date=t.date().isoformat(),unresolved=True)
    if prior:
        t,row,title=max(prior,key=lambda a:a[0])
        return dict(status='Nyligt emissionsbesked; aktuell status okänd',title=title,url=row.get('url'),date=t.date().isoformat(),unresolved=True)
    return {}

def assess_risk(item,history):
    context=item.get('market_context') or {}
    research=context.get('research') or {}
    daily=research.get('daily_risk') or {}
    exp=research.get('expectation') or {}
    health=research.get('health') or {}
    profile=item.get('company_profile') or {}
    flags=[]
    def add(code,label,severity):flags.append(dict(code=code,label=label,severity=severity))
    if item.get('news_type')=='Skuldfinansiering' and item.get('category')=='FINANSIERING – GRANSKA':
        add('credit_terms','Finansieringsvillkor och resultateffekt kräver granskning',2)
    financing=financing_context(item,history)
    if financing.get('unresolved'):add('financing','Tidigare emissionsbesked – status/villkor måste verifieras',3)
    elif financing:add('recent_financing','Nyligt emissionsutfall – kontrollera kapitalstruktur',1)
    if (research.get('features') or {}).get('financing_risk'):add('funding','Finansiell risk anges i nyhetstexten',3)
    margin=health.get('operatingMargins',profile.get('operatingMargins'))
    if finite(margin) and margin<=-1:add('loss','Rapporterad rörelsemarginal under −100 %',2)
    elif finite(margin) and margin<0:add('loss','Negativ rapporterad rörelsemarginal',1)
    turnover=daily.get('median_turnover_sek')
    if finite(turnover) and turnover<100000:add('liquidity','Mycket låg normal dagsomsättning (<100 tkr, proxy)',3)
    elif finite(turnover) and turnover<500000:add('liquidity','Låg normal dagsomsättning (<500 tkr, proxy)',2)
    atr=daily.get('atr14_pct')
    if finite(atr) and atr>=15:add('volatility','Extrem normal dagsrörelse (ATR14 ≥15 %)',2)
    elif finite(atr) and atr>=8:add('volatility','Hög volatilitet (ATR14 ≥8 %)',1)
    if exp.get('unusual_price') and exp.get('unusual_volume'):add('expectation','Ovanlig kursrörelse och volym före nyheten',2)
    ret=(context.get('returns') or {}).get('20')
    if finite(ret) and ret<=-40:add('drawdown','Nedgång ≥40 % senaste 20 börsdagarna (justerade kurser)',2)
    if item.get('news_type') in ('Produktlansering','Kommersiell produktlansering') and not positive((item.get('decision_metrics') or {}).get('amount')):
        add('unquantified','Produktnyhet utan kvantifierad ekonomisk effekt',1)
    points=sum(x['severity'] for x in flags)
    level='Mycket hög' if points>=7 else 'Hög' if points>=4 or any(x['severity']==3 for x in flags) else 'Förhöjd' if points>=2 else 'Låg identifierad' if daily and health else 'Otillräckligt underlag'
    return dict(version='4.9',level=level,flags=sorted(flags,key=lambda x:-x['severity']),financing=financing,
                data_quality='Delvis' if not daily or not health else 'Tillgängliga historiska indikatorer',
                forecast_hold=level in ('Hög','Mycket hög'),method='Regelbaserad riskhypotes, ej kalibrerad sannolikhet')
