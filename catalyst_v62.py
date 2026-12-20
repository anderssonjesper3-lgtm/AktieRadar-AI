"""News-only hypotheses. Two narrow event classes can issue a watch, never an order."""
import re
from datetime import timedelta
from statistics import median
from urllib.parse import urlsplit
from analysis_v4 import monetary_values,ratio
from forecast_v59 import stamp,num,read

REPEAT=r'\b(?:uppföljningsorder|följdorder|tilläggsorder|repeat order|follow[- ](?:up|on) order|additional order)s?\b'
ORDER=r'\b(?:orders?|ordrar|beställning(?:ar)?|utvecklingsorder|serieorder)\b|'+REPEAT
TRIAL=r'\bpositiv\w*[^.!?]{0,90}(?:studiedata|studieresultat|trial (?:data|results)|clinical (?:data|results)|fas [123]|phase [123])'
PARTNER=r'(?:forskningssamarbete med|research collaboration with|samarbete med|collaboration with)\s+([A-ZÅÄÖ][\w.-]+)'
DANGER=r'non.binding|icke.bindande|avsiktsförklaring|letter of intent|no guaranteed|utan garanterad|villkorad|subject to (?:contract|final)|inställd|annuller|cancelled|terminated|termination of|avbruten|missed (?:its )?primary|did not (?:meet|reach)|uppnådde inte|inte uppnå|failed to meet|not statistically significant|ej statistiskt signifikant|vinstvarning|profit warning|going concern|rights issue|företrädesemission|nyemission|kapitalbrist|pre.order|förhandsbeställning'
def found(pattern,s):
    return bool(re.search(pattern,s,re.I))

def partner(title):
    m=re.search(PARTNER,title,re.I)
    return m[1].rstrip('.').casefold() if m and m[1][0].isupper() else ''

def twin(a,b):
    # Caller already checks exact minute, issuer, and different languages.
    x,y=a['title'],b['title']
    def codes(t):
        return set(re.findall(r'\b[A-Z0-9]{2,}(?:-[A-Z0-9]{2,})+',t))
    return bool(found(TRIAL,x) and found(TRIAL,y) and partner(x) and partner(x)==partner(y)
                and codes(x) and codes(x)==codes(y) and not found(DANGER,x+' '+y))

def facts(item):
    title=item.get('title') or ''
    body=' '.join((item.get('article_text') or '').split())[:3800]
    lead=body[len(title):] if body.casefold().startswith(title.casefold()) else body
    text=title+' '+lead
    order=found(ORDER,title)
    repeat=found(REPEAT,title)
    amount=None
    if order:
        normalized=re.sub(r'\beuros?\b','EUR',title,flags=re.I)
        normalized=re.sub(r'(?<=\d),(?=\d{3}\b)','',normalized) if found(r'\b(?:EUR|USD|SEK)\s*\d',normalized) else normalized
        amounts=monetary_values(normalized)
        if len(amounts)==1 and not found(r'\d\s*[-–]\s*\d|upp till|up to|market cap|börsvärde',title):
            amount=amounts[0]
    customer=found(r'återkommande kund|befintlig kund|tidigare lagt ordrar|existing customer|repeat customer|returning customer',lead)
    increase=found(r'ökar (?:nu )?sina inköp|ökade volymer|increases? (?:its )?(?:orders|purchases)|increased volumes',lead)
    confirmed=found(r'erhållit|mottagit|har fått|has received|has secured|has been awarded|lagt (?:en )?order',lead[:1500])
    positive=found(TRIAL,title)
    name=partner(title)
    research=bool(name and found(r'(?:inlett|ingått|startat|entered|initiated|started|established).{0,85}(?:forskningssamarbete med|research collaboration with)\s+'+re.escape(name)+r'\b',lead))
    results=positive and found(r'patient(?:s|er)?\b|deltagare|participants',lead) and found(r'respons|response|efficacy|effekt|utfall|endpoint|resultat|improved|förbättr',lead)
    flags=[]
    if found(DANGER,text):flags.append('Villkor, negativt besked eller finansieringsrisk')
    if found(r'ramavtal|framework agreement',title) and not found(r'garanterad minimivolym|guaranteed minimum',lead):
        flags.append('Ramavtal utan styrkt minimivolym')
    if found(r'planerar|plans to|avser att|intends to|förväntas få|may receive',title):
        flags.append('Planerat besked')
    special='Följdorder' if repeat and customer and amount and confirmed else 'Studiedata och forskningssamarbete' if results and research else None
    tags=[]
    def add(test,label,points):
        if test:tags.append((label,points))
    add(order,'Order',10)
    add(repeat,'Följdorder',12)
    add(order and customer,'Återkommande kund',8)
    add(order and increase,'Ökade inköp',8)
    add(amount is not None,'Belopp i rubriken',10)
    add(found(r'utvecklingsorder|development order',title),'Utvecklingsorder',3)
    add(found(r'serieproduktion|series production|volume production|serieorder',title),'Serieproduktion',12)
    add(found(r'ny marknad|new market|första kommersiella|first commercial',title),'Ny marknad eller kommersialisering',10)
    add(found(r'studiestart|initiates (?:a )?(?:phase|clinical)|startar (?:en )?fas',title),'Studiestart',3)
    add(results,'Positiva studiedata',23)
    add(research,'Nytt forskningssamarbete med '+name,12)
    add(found(r'(?:met|achieved) (?:its |the )?primary endpoint|uppnådde (?:sitt )?primära effektmått',text) and not flags,'Primärt effektmått nått',13)
    add(found(r'(?:fda|ema).{0,30}(?:approves|approval|godkän)|marknadsgodkännande',title) and not found(r'ansök|appl(?:y|ication)|seek',title),'Myndighetsgodkännande',22)
    add(found(r'licensavtal|licen[cs]e agreement',title) and found(r'upfront|förskottsbetalning',lead),'Licens och förskott',20)
    add(results and research,'Samverkande besked',10)
    notes=[]
    if positive or research:
        phase=re.search(r'\b(?:phase|fas)\s*([1234][ab]?|iv|iii|ii|i)\b',lead,re.I)
        words='en två tre fyra fem sex sju åtta nio tio elva tolv one two three four five six seven eight nine ten eleven twelve'.split()
        counts=re.sub(r'\b('+'|'.join(words)+r')(?=\s+(?:patienter|deltagare|patients|participants)\b)',
                      lambda m:str(words.index(m[1].lower())%12+1),lead,flags=re.I)
        size=re.search(r'\b(\d{1,5})\s+(?:patients|patienter|deltagare|participants)\b',counts,re.I)
        notes.append(('Fas '+phase[1] if phase else 'Fas ej verifierad')+' · '+(size[1]+' deltagare nämns' if size else 'Antal ej verifierat'))
        add(phase and phase[1].lower() in ('1','1a','1b','i','ia','ib'),'Tidig studie',-5)
        add(size and int(size[1])<20,'Litet redovisat antal',-4)
        if research:notes.append('Forskningssamarbete ger ingen säker intäkt')
    return special,amount,tags,notes,flags

def enrich(item):
    special,amount,tags,notes,flags=facts(item)
    profile=item.get('company_profile') or {}
    if amount:
        metrics=dict(item.get('decision_metrics') or {})
        if not metrics.get('amount') and special=='Följdorder' and not flags:
            metrics.update(amount=amount['amount'],currency=amount['currency'],amount_label='Ordervärde enligt rubrik')
            item['decision_metrics']=metrics
        notes.append(f"{amount['amount']:,.0f} {amount['currency']}".replace(',',' '))
        share=ratio(amount,profile,'totalRevenue','financialCurrency')
        if num(share):
            if special=='Följdorder' and not flags and item.get('decision_metrics',{}).get('amount')==amount['amount']:
                metrics.setdefault('revenue_pct',share)
            notes.append(f'Order / årsomsättning {share:.2f} %')
            tags.append(('Relativ orderstorlek',12 if share>=10 else 7 if share>=2 else 1))
    # Resolve a previously unclassified translation only on explicit evidence.
    if (special and not flags and item.get('article_status')=='ok' and item.get('news_score') is None
            and item.get('direction') not in ('Negativ','Blandad') and item.get('news_type') in (None,'Ej klassificerad')):
        item.update(news_score=50,news_type='Kliniska data och samarbete' if special!='Följdorder' else 'Order',
                    direction='Positiv',confidence='Medel',analysis_signal='AVVAKTA',basis_v62=True)
    item['facts62']=dict(special=special,tags=tags,notes=notes,flags=flags)

def evaluate(item,now,concrete,history=None):
    info=item.get('facts62') or {}
    tags=list(info.get('tags',[]))
    reasons=list(info.get('flags',[]))
    risk=item.get('risk_v49') or {}
    ctx=item.get('market_context') or {}
    profile=item.get('company_profile') or {}
    cap=profile.get('marketCap')
    if num(cap) and 0<cap<1e9 and profile.get('currency')=='SEK':tags.append(('Börsvärde under 1 mdkr',8))
    turnover=(((ctx.get('research') or {}).get('daily_risk') or {}).get('median_turnover_sek'))
    if num(turnover) and 0<turnover<500000:tags.append(('Låg likviditet · högre risk',4))
    if any(x.get('code') in ('funding','financing') for x in risk.get('flags',[])):
        tags.append(('Finansieringsrisk',-20));reasons.append('Finansieringsrisk')
    previous=ctx.get('returns') or {}
    if any(num(previous.get(k)) and previous[k]>=v for k,v in [('1',5),('5',10)]):
        tags.append(('Redan stark kursuppgång',-12))
    pub=stamp(item.get('published'))
    if history is None:history=read('reaction_history_v57.json').get('cases',[])
    peaks={}
    for c in history:
        when=stamp(c.get('available_at'))
        peak=(c.get('total') or {}).get('favorable')
        if c.get('company')==item.get('company') and c.get('direction')=='Positiv' and pub and when and when<pub and num(peak):
            peaks.setdefault(when.date(),peak)
    if len(peaks)>=3 and median(peaks.values())>=5:tags.append(('Tidigare stora reaktioner',7))
    score=item.get('news_score')
    score=score if num(score) else 0
    burst=round(max(0,min(100,score*.6+sum(n for _,n in tags))))
    entry=((item.get('forecast_v59') or {}).get('first60') or {}).get('priority')
    routes=[]
    if score>=70:routes.append('Stark nyhet')
    if score>=50 and burst>=75:routes.append('Explosiv nyhet')
    if score>=50 and num(entry) and entry>=70:routes.append('Entrémöjlighet')
    if item.get('direction')!='Positiv':reasons.append('Ingen entydig positiv riktning')
    if item.get('segment_verified') is not True:reasons.append('Segment ej verifierat')
    if not pub or item.get('publication_precision')!='exact' or not timedelta(0)<=now-pub<=timedelta(minutes=45):reasons.append('Osäker eller äldre publicering')
    if item.get('article_status')!='ok' or not item.get('article_text') or item.get('confidence') not in ('Medel','Hög'):reasons.append('Artikelunderlag otillräckligt')
    host=(urlsplit(item.get('url') or '').hostname or '').lower()
    if not any(host==d or host.endswith('.'+d) for d in ('mfn.se','cision.com','globenewswire.com','nasdaq.com','bequoted.com','newsweb.oslobors.no')):
        reasons.append('Källa utanför verifierade pressflöden')
    if item.get('news_type')=='Extern analys' or item.get('source')=='TED':reasons.append('Ej bolagsmeddelande')
    if risk.get('level') not in ('Förhöjd','Låg identifierad') or risk.get('forecast_hold') or (item.get('reaction_v57') or {}).get('risk_reference'):
        reasons.append('Hög risk eller otillräckligt riskunderlag')
    old=list((item.get('segment_policy_v58') or {}).get('reasons',[]))
    if item.get('basis_v62'):old.append('Tidigare oklassificerad språkversion')
    if score<50:old.append('Under 50 nyhetspoäng')
    elif score<60 and not concrete:old.append('Konkret händelse saknades i 5.8')
    elif score>=70 and item.get('analysis_signal')!='VAKTA':old.append('Stark signal ej bekräftad')
    live=bool(info.get('special') and 'Explosiv nyhet' in routes and not reasons and item.get('segment') in ('Small Cap','First North'))
    return dict(version='6.2',burst=burst,entry=entry,routes=routes,live=live,shadow=bool(routes and not reasons and not live),
                reasons=reasons,old=old,tags=tags,notes=info.get('notes',[]),special=info.get('special'),at=now.isoformat())

def lines(x):
    if not x:return []
    factors=[label for label,n in x['tags'] if n>0 and 'risk' not in label]
    risks=[label for label,n in x['tags'] if n<0 or 'risk' in label]
    out=[('Explosionspotential',str(x['burst'])+'/100 · preliminär poäng')]
    if factors:out.append(('Drivkrafter',' · '.join(factors[:5])))
    if x['notes']:out.append(('Underlag',' · '.join(x['notes'])))
    if risks:out.append(('Osäkerhet',' · '.join(risks)))
    return out
