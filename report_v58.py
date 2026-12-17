"""Conservative bilingual earnings assessment. Only article evidence; no invented consensus."""
import re,math
from segment_v58 import label,category,num
N=r'([+\-−]?\s*\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?)'
UNIT=r'(?:MSEK|MEUR|MUSD|MDSEK|BSEK|SEK\s*(?:million|billion)|EUR\s*(?:million|billion)|USD\s*(?:million|billion)|miljoner(?: kronor| SEK)?|million(?: SEK| EUR| USD)?|%)'
def parse(s):
    try:return float(s.replace('−','-').replace(' ','').replace('\u00a0','').replace(',','.'))
    except (ValueError,AttributeError):return None
METRICS={'Omsättning':r'nettoomsättning(?:en)?|net sales|net revenues?|revenue(?:s)?','Rörelseresultat':r'justerat rörelseresultat(?:et)?|rörelseresultat(?:et)?|adjusted operating profit|operating profit|adjusted EBITA?|EBITA?|EBITDA',
         'Vinst per aktie':r'resultat(?:et)? per aktie|vinst per aktie|earnings per share|EPS','Kassaflöde':r'operativt kassaflöde(?:t)?|cash flow from operating activities|operating cash flow|free cash flow|fritt kassaflöde(?:t)?'}
def extract(body):
    result={}
    for key,metric in METRICS.items():
        # Current-period number and parenthesized same-period prior year.
        p=r'\b(?:'+metric+r')\b\s*(?:före utspädning|after dilution|before dilution|adjusted)?\s*(?:uppgick till|amounted to|was|were|totalled|totaled|var|:|=|(?:increased|decreased|grew|fell|ökade|minskade|steg|sjönk) (?:by |med )?[0-9.,]+\s*(?:%|percent|per cent|procent)\s*(?:to|till))?\s*(?:SEK|EUR|USD|MSEK|MEUR|MUSD)?\s*'+N+r'\s*(?:'+UNIT+r'|SEK|EUR|USD)?\s*\(\s*'+N+r'\s*(?:'+UNIT+r'|SEK|EUR|USD)?\s*\)'
        m=re.search(p,body,re.I)
        if m:
            a,b=map(parse,m.groups()[-2:])
            if a is not None and b is not None:
                change=100*(a-b)/abs(b) if b else None
                result[key]={'actual':a,'prior':b,'change_pct':round(change,1) if change is not None else None,'evidence':m.group(0)[:180]}
    return result
GUIDE_UP=r'\b(?:raises? (?:its |the )?(?:full.year |2026 |2027 )?(?:guidance|outlook|forecast)|höjer (?:sin |bolagets )?(?:helårs|resultat|vinst)?prognos(?:en)?|uppreviderar prognosen|revises? (?:its )?(?:guidance|outlook) upwards)\b'
GUIDE_DOWN=r'\b(?:lowers? (?:its |the )?(?:full.year |2026 |2027 )?(?:guidance|outlook|forecast)|cuts? (?:its )?(?:guidance|outlook)|sänker (?:sin |bolagets )?(?:helårs|resultat|vinst)?prognos(?:en)?|withdraws guidance|drar tillbaka prognosen|profit warning|vinstvarning)\b'
GUIDE_SAME=r'\b(?:maintains? (?:its )?(?:guidance|outlook)|reiterates? (?:its )?(?:guidance|outlook)|oförändrad prognos|bibehåller prognosen)\b'
# Evidence must explicitly refer to analysts/market consensus, not management's own target.
CONS_UP=r'(?:överträffade|översteg|bättre än|above|exceeded|beat|ahead of)\s+(?:consensus(?:\s+(?:estimates|expectations|forecast))?|(?:analytikernas|marknadens|analysts[’\x27]?|market|the market[’\x27]?)\s+(?:förväntningar|estimates|expectations|forecast|prognos(?:er)?))'
CONS_DOWN=r'(?:understeg|sämre än|lägre än|below|missed|fell short of)\s+(?:consensus(?:\s+(?:estimates|expectations|forecast))?|(?:analytikernas|marknadens|analysts[’\x27]?|market|the market[’\x27]?)\s+(?:förväntningar|estimates|expectations|forecast|prognos(?:er)?))'
def assess(item):
    if label(item) not in ('Large Cap','OMXS30') or category(item)!='Rapport':return None
    if item.get('article_status')!='ok' or not item.get('article_text') or item.get('news_type')=='Extern analys':return None
    body=str(item['article_text'])[:12000];title=str(item.get('title',''))
    if re.search(r'invitation|inbjudan|will present|will publish|publiceras den|webcast|kallelse|uppdaterad finansiell kalender',title,re.I):return None
    # Never infer a consensus beat from a year-over-year comparison. Restrict pairs to first report section.
    section=body[:4500]
    boundary=re.search(r'\b(?:NINE MONTHS|SIX MONTHS|NIO MÅNADER|SEX MÅNADER)\b',section[200:],re.I)
    if boundary:section=section[:200+boundary.start()]
    metrics=extract(section)
    neg=bool(re.search(GUIDE_DOWN,title+' '+body,re.I));pos=bool(re.search(GUIDE_UP,title+' '+body,re.I))
    same=bool(re.search(GUIDE_SAME,title+' '+body,re.I))
    up=bool(re.search(CONS_UP,body,re.I));down=bool(re.search(CONS_DOWN,body,re.I))
    expectation='Artikel anger över konsensus' if up and not down else 'Artikel anger under konsensus' if down and not up else 'Motstridiga konsensusuppgifter' if up and down else 'Konsensus saknas – jämför endast rapporterat utfall'
    guidance='Blandat prognosbesked' if pos and neg else 'Sänkt/indragen prognos' if neg else 'Höjd prognos' if pos else 'Oförändrad prognos' if same else 'Ingen verifierad prognosändring'
    vals={k:v['change_pct'] for k,v in metrics.items() if num(v['change_pct'])}
    strong=sum(v>=10 for v in vals.values());weak=sum(v<=-10 for v in vals.values())
    profit=any(vals.get(k,0)>=10 for k in ('Rörelseresultat','Vinst per aktie','Kassaflöde'))
    profit_down=any(vals.get(k,0)<=-10 for k in ('Rörelseresultat','Vinst per aktie','Kassaflöde'))
    summary=' · '.join(f'{k} {v:+.1f}% mot jämförelseperiod' for k,v in vals.items())
    direction='Oklar'; score=None
    if neg or down:
        if not (pos or up):direction,score='Negativ',82 if neg and down else 75
    elif (pos or up) and not profit_down:
        direction,score='Positiv',85 if pos and up else 77
    elif strong>=2 and profit and not weak:direction,score='Positiv',67
    elif weak>=2 and profit_down and not strong:direction,score='Negativ',67
    elif pos or up or (strong and weak):direction='Blandad'
    return dict(expectation=expectation,guidance=guidance,metrics=metrics,summary=summary,direction=direction,score=score,
                method='Artikelns uttryckliga konsensusutsaga eller jämförelseperiod; ingen extern konsensus automatiskt antagen.')
def apply(item):
    r=assess(item)
    if not r:return
    item['report_v58']=r
    # Respect existing serious-risk classification; do not override negative risks with positive report heuristics.
    if item.get('direction')=='Negativ' and r['direction']=='Positiv' and (item.get('news_score') or 0)>=70:return
    if r['score'] is None:
        if r['direction']=='Blandad' and item.get('direction')=='Positiv':
            item.update(direction='Blandad',analysis_signal='AVVAKTA',news_score=min(64,item.get('news_score') or 64))
        return
    if item.get('decision_basis')!='Hämtad artikeltext' or any('kapats' in str(x) for x in item.get('decision_missing',[])):return
    score=r['score']
    if not r['metrics'] and r['guidance']=='Ingen verifierad prognosändring':return
    item.update(news_type='Rapport',news_score=score,direction=r['direction'],confidence='Medel',importance='Hög' if score>=70 else 'Medel',
        analysis_signal=('VAKTA' if r['direction']=='Positiv' else 'BEAR – VAKTA') if score>=70 else 'AVVAKTA')
    item['economic_case']='. '.join(x for x in (r['summary'],r['guidance'],r['expectation']) if x)
    item['score_components']=dict(item.get('score_components') or {},**{'5.8 rapportbedömning':score})
