"""Rule-based event assessment. Facts, economic implications and uncertainty stay separate."""
import math
from guard_v62 import financing, EXPLANATION
import re
from urllib.parse import urlparse

MONEY = re.compile(
    r'(?<![\w.,])(?:(SEK|EUR|USD|NOK|DKK|GBP|MSEK|MDSEK|BSEK|MEUR|MUSD)\s*'
    r'(\d+(?:[.,]\d+)?(?:[ \u00a0]\d{3})*)\s*(million(?:s)?|miljoner|billion|miljarder|m\b|bn\b)?'
    r'|(\d+(?:[.,]\d+)?(?:[ \u00a0]\d{3})*)\s*(MSEK|MDSEK|BSEK|MEUR|MUSD|miljoner(?:\s+(?:(?:svenska|norska|danska)\s+)?(?:kronor|SEK|EUR|USD|NOK|DKK))|miljarder\s+(?:kronor|SEK)|million\s+(?:SEK|EUR|USD|NOK|DKK)|billion\s+(?:SEK|EUR|USD)|SEK|EUR|USD|NOK|DKK))\b',re.I)
WORDS={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,
       'ett':1,'en':1,'två':2,'tre':3,'fyra':4,'fem':5,'sex':6,'sju':7,'åtta':8,'nio':9,'tio':10}
def rx(pattern,text):
    return re.search(pattern,text or '',re.I)
def positive_number(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0
def clean_text(text):
    text=' '.join((text or '').replace('\u00a0',' ').split())
    # Remove boilerplate following the news, not the headline or financial facts.
    end=rx(r'\b(?:for further information(?:, please contact)?|för ytterligare information|for more information,? please contact|important information|viktig information|forward-looking statements|framåtblickande uttalanden)\s*[:.]',text)
    if end and end.start()>200:
        text=text[:end.start()]
    return text
def monetary_values(text):
    out=[]
    for m in MONEY.finditer(text or ''):
        prefix,n,scale,suffix_n,suffix=m.groups()
        unit=(prefix or suffix).upper()
        number=n or suffix_n
        try:
            number=number.replace(' ','').replace('\u00a0','')
            if prefix and not scale and re.fullmatch(r'\d{1,3}(?:,\d{3})+',number):
                number=number.replace(',','')
            value=float(number.replace(',','.'))
        except ValueError:
            continue
        if unit in ('MSEK','MEUR','MUSD','MDSEK','BSEK'):
            currency={'MSEK':'SEK','MEUR':'EUR','MUSD':'USD','MDSEK':'SEK','BSEK':'SEK'}[unit]
            value*=1e9 if unit in ('MDSEK','BSEK') else 1e6
        elif prefix:
            currency=unit
            if scale:
                value*=1e9 if scale.lower() in ('billion','miljarder','bn') else 1e6
        else:
            currency='NOK' if 'NORSKA KRONOR' in unit else 'DKK' if 'DANSKA KRONOR' in unit else 'SEK' if 'KRONOR' in unit else unit.split()[-1]
            if unit.startswith(('MILJON','MILLION')): value*=1e6
            if unit.startswith(('MILJARD','BILLION')): value*=1e9
        if positive_number(value):
            out.append(dict(amount=value,currency=currency,original=m.group(),start=m.start(),end=m.end()))
    return out
def amount_near(text,pattern):
    """Only take unambiguous amounts in the same short clause as the label."""
    for match in re.finditer(pattern,text,re.I):
        following=text[match.end():match.end()+110]
        vals=monetary_values(following)
        if vals and vals[0]['start']<=65:
            # Stop at an intervening sentence boundary.
            before=following[:vals[0]['start']]
            if not rx(r'[.!?]\s+[A-ZÅÄÖ]',before):
                return vals[0]
    return None
def contract_amount(title,body):
    # A single stated amount in the contract headline is safest.
    vals=monetary_values(title)
    if len(vals)==1: return vals[0]
    if len(vals)>1: return None
    return amount_near(body,r'\b(?:beräknat ordervärde|beräknade ordervärdet|ordervärdet|ordervärde|avtalsvärdet|avtalsvärde|estimated order value|total contract value|contract value|order value|contract,?\s+valued at|order,?\s+valued at|avtalet är värt|avtalet uppgår till)\b')
def duration_years(title,body):
    num=r'(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|ett|en|två|tre|fyra|fem|sex|sju|åtta|nio|tio)'
    patterns=[num+r'[- ]year\s+(?:contract|agreement|term)',
              num+r'årig(?:t|a)?\s+(?:avtal|kontrakt)',
              r'(?:avtalstid|löptid|contract duration|contract term|contract has a|agreement has a|term of)\s*(?:om|på|of|is|a)?\s*'+num+r'[- ]*(?:år|years?)',
              r'(?:contract|agreement)\s+(?:has a|runs for|for a period of)\s*'+num+r'[- ]*(?:year|years)',
              r'(?:under en|over a)\s*'+num+r'[- ]*(?:årsperiod|year period)']
    for text in (title,body[:3000]):
        for p in patterns:
            m=rx(p,text)
            if m:
                v=m[1].lower();y=int(v) if v.isdigit() else WORDS.get(v)
                if y and 1<=y<=30:return y
    return None
def ratio(amount,profile,key,currency_key):
    v=profile.get(key)
    if not amount or not positive_number(v):return None
    from market_context import converted
    value=converted(amount['amount'],amount['currency'],str(profile.get(currency_key,'')).upper(),profile.get('_fx_rates',{}))
    return round(100*value/v,2) if positive_number(value) else None
def fmt_amount(v):
    a=v['amount']; c=v['currency']
    n=f'{a/1e6:,.2f}'.rstrip('0').rstrip('.').replace(',',' ').replace('.',',')
    return n+' miljoner '+c
def fmt_pct(v):
    return f'{v:.2f}'.replace('.',',')+' %'
def evidence(body,patterns,limit=3):
    parts=re.split(r'(?<=[.!?])\s+(?=[A-ZÅÄÖ“”])|\n+',body)
    out=[]
    for p in patterns:
        for sent in parts:
            sent=sent.strip()
            if sent and len(sent)<=950 and rx(p,sent) and sent not in out:
                out.append(sent[:650]);break
        if len(out)>=limit: break
    return out

def assess_v4(item,article,profile,legacy):
    """Inputs are already retrieved; no network, no paid API. Scores are heuristic."""
    title=item.get('title','')
    t=title.casefold()
    raw=article.get('text','') or ''
    body=clean_text(raw) if article.get('status')=='ok' else ''
    full=bool(body and len(body)>len(title)+35)
    url=item.get('url','')
    path=urlparse(url).path.lower()
    result=dict(legacy)
    kind=result.get('news_type','Övrigt')
    direction=result.get('direction',item.get('direction','Oklar'))
    score=result.get('news_score')
    case=result.get('economic_case','Ingen tydlig direkt ekonomisk effekt identifierad.')
    risk=result.get('risk','Kontrollera originalmeddelandet.')
    facts=[]; missing=[]; components={}; metrics={}; known=False
    novelty='Ny information; tidigare förväntningar ej verifierade'
    # Actual source identity, not incidental mention of a research house.
    research=bool(rx(r'/a/(?:redeye|carnegie|dnb-carnegie|analysguiden|kalqyl|penser|abg-sundal-collier|naventus)/',path)
        or rx(r'redeye.s analyst published a research note|this is a press release from (?:redeye|dnb carnegie)|a new dnb carnegie commissioned research report',body[:1100]))
    prior=bool(rx(r'som tidigare kommunicerats|as previously announced|previously communicated intention|offentliggjorde.{0,100}att avtal hade ingåtts|previously announced.{0,100}agreement',body[:2500]))
    if prior: novelty='Tidigare aviserad händelse; nytt besked kan minska osäkerhet'
    if research:
        kind,direction,score='Extern analys','Neutral',20
        case='Analyskommentar från tredje part, inte ett nytt bolagsbesked.'
        risk='Underliggande analys kan vara uppdragsfinansierad eller avse redan känd information.'
        facts=['Extern analysnotis. Ingen ny bolagshändelse verifierad.']; known=True
    elif rx(r'\b(?:profit warning|vinstvarning|withdraws guidance|drar tillbaka prognos|lowers guidance|sänker prognosen|files for bankruptcy|ansöker om konkurs|företagsrekonstruktion)\b',t):
        kind='Finansiell kris' if rx(r'bankruptcy|konkurs|rekonstruktion',t) else 'Vinstvarning'
        direction,score='Negativ',95 if kind=='Finansiell kris' else 90
        case='Försämrade resultat- eller finansieringsutsikter kan pressa värderingen.'
        risk='Jämför tidigare prognos och kontrollera likviditet samt eventuell handelsrisk.'
        facts=[title];known=True
    elif rx(r'\b(?:kontrollstämma|liquidation purposes|control balance sheet|kontrollbalansräkning)\b',t) or (rx(r'bolagsstämma|general meeting',t) and rx(r'första kontrollstämma|andra kontrollstämma|second meeting for liquidation purposes|first meeting for liquidation purposes',body[:1200])):
        kind,direction,score='Kapitalbrist / kontrollstämma','Blandad',65
        case='Kontrollstämma visar att kapitalbasen har behövt bedömas.'
        risk='Utfallet och eventuell återställd kapitalbas måste kontrolleras; finansieringsrisk kan kvarstå.'
        continued=rx(r'beslutade.{0,150}(?:driva verksamheten vidare|fortsatt ska bedriva verksamhet|inte gå i likvidation)|resolved.{0,150}(?:continue (?:its )?operations|not enter liquidation)',body)
        restored=rx(r'eget kapital.{0,45}(?:helt återställt|fullt återställt)|equity.{0,45}(?:fully restored|fully recovered)',body)
        if continued:
            facts.append('Stämman beslutade att fortsätta verksamheten.')
            case='Beslut om fortsatt verksamhet minskar omedelbar likvidationsrisk.'
        if restored:
            facts.append('Kontrollbalansräkningen anger att eget kapital är återställt.')
            score=60
        if rx(r'beslutade att (?:bolaget ska )?gå i likvidation|resolved to liquidate the company|resolved that the company (?:shall|should) enter liquidation',body):
            direction,score='Negativ',90
            facts.append('Stämman beslutade om likvidation.')
            risk='Likvidationsutfall och handelsmöjlighet kan vara osäkra.'
        if not facts:missing.append('Stämmans faktiska beslut har inte identifierats.')
        known=True
    elif rx(r'(?:repurchased|repurchases?|repurchase of|återköpt|återköp av).{0,80}(?:own shares|shares|egna aktier|aktier).{0,60}(?:week|vecka|january|february|march|april|may|june|july|august|september|october|november|december|period|during|under|januari|februari|mars|maj|juni|juli|augusti|oktober)',t):
        kind,direction,score='Löpande återköp','Neutral',15
        case='Redovisning av genomförda köp inom ett befintligt program, inte en ny order.'
        risk='Ny information kan finnas om programmet ändras.';facts=[title];known=True
    elif rx(r'aktieåterköpsprogram|återköpsprogram|share buy[- ]?back program|normal course issuer bid',t):
        kind,direction,score='Återköpsprogram','Positiv',55
        amount=monetary_values(title)
        amount=amount[0] if len(amount)==1 else amount_near(body,r'(?:program(?:met|me)?\s+(?:av egna aktier\s+)?(?:om|of|up to|på upp till)|upp till|not exceed)')
        if amount:
            metrics.update(amount=amount['amount'],currency=amount['currency'],amount_label='Maximalt återköpsbelopp')
            cap=ratio(amount,profile,'marketCap','currency')
            if cap is not None: metrics['market_cap_pct']=cap;score=60 if cap>=5 else 55
            facts.append('Programbelopp: '+fmt_amount(amount)+'.')
        case='Återköp kan stödja efterfrågan på aktien och återföra kapital till ägarna.'
        risk='Ett maximalt programbelopp är inte ett genomfört köp. Likviditet och pris spelar roll.'
        if prior or rx(r'renewal|förnyar',t): score=min(score,55)
        known=True
    elif rx(r'(?:slutför|slutfört|completes|completed).{0,80}(?:avyttring|sale|divestment)',t):
        kind,direction,score='Slutförd avyttring','Positiv',60
        sale=amount_near(body,r'köpeskillingen|purchase price|consideration amounts to')
        surplus=amount_near(body,r'överskottskapital(?:et)?\s+ökar|increase(?:s)? (?:the bank.s )?excess capital|excess capital (?:increases|will increase)')
        if sale:
            facts.append('Köpeskilling: '+fmt_amount(sale)+'.')
            metrics.update(amount=sale['amount'],currency=sale['currency'],amount_label='Köpeskilling')
        if surplus:
            facts.append('Angiven ökning av överskottskapital: '+fmt_amount(surplus)+'.')
            metrics['capital_release']=surplus['amount'];metrics['capital_currency']=surplus['currency']
            cap=ratio(surplus,profile,'marketCap','currency')
            if cap is not None: metrics['capital_to_market_cap_pct']=cap
            score=70 if cap is not None and cap>=5 else 65
        cet=rx(r'(?:kärnprimärkapitalrelation|cet1 ratio).{0,65}?(\d+(?:[.,]\d+)?)\s*(?:procentenheter|percentage points)',body)
        if cet: facts.append('Kärnprimärkapitalrelation: +'+cet[1]+' procentenheter enligt bolaget.')
        if rx(r'inga materiella resultatmässiga effekter|inte medföra några materiella resultatmässiga effekter|no material impact on (?:the )?(?:earnings|profit|results)',body):
            facts.append('Bolaget väntar ingen materiell resultateffekt.')
        if prior: score=min(score,65)
        case='Slutförd avyttring kan frigöra kapital och minska risk utan att ge motsvarande resultateffekt.'
        risk='Avyttringen kan redan vara inprisad. Köpeskilling är inte vinst.'
        known=True
    elif financing(item, body):
        kind,direction,score='Skuldfinansiering','Blandad',40
        case=EXPLANATION
        risk='Kontrollera ränta, säkerheter, villkor och vem som står för finansieringen.'
        components={'Finansiering med oklar resultateffekt':40}
        result.update(category='FINANSIERING – GRANSKA',order_comparison=None)
        known=True
    elif rx(r'(?:förlänger|extends).{0,50}(?:löptid|maturity).{0,40}(?:obligation|bond)|(?:obligationslån|bond).{0,60}(?:förläng|extension)',t):
        kind,direction,score='Skuldfinansiering','Blandad',65
        amount=amount_near(body,r'utestående nominella obligationsbeloppet|outstanding nominal amount of the bond')
        if amount:
            metrics.update(amount=amount['amount'],currency=amount['currency'],amount_label='Utestående obligationsbelopp')
            facts.append('Utestående obligation: '+fmt_amount(amount)+'.')
        rate=rx(r'(?:årlig ränta|annual interest rate|ränta)\s*(?:om|på|of|is|:)?\s*(\d+(?:[.,]\d+)?)\s*(?:procent|per cent|percent|%)',body)
        if not rate: rate=rx(r'(\d+(?:[.,]\d+)?)\s*(?:procent|per cent|percent|%)\s*(?:annual )?interest rate',body)
        if not rate: rate=rx(r'interest rate of\s*(\d+(?:[.,]\d+)?)\s*(?:per cent|percent|%)',body)
        if rate: facts.append('Angiven årlig ränta: '+rate[1]+' %.')
        maturity=rx(r'(?:slutliga återbetalningsdag|final maturity date).{0,80}(?:till|to)\s+(?:den\s+)?(\d{1,2}\s+[A-Za-zåäöÅÄÖ]+\s+20\d{2})',body)
        if maturity:facts.append('Ny förfallodag: '+maturity[1]+'.')
        if not amount:missing.append('Obligationens nominella belopp kunde inte identifieras.')
        if not rate:missing.append('Räntan kunde inte identifieras.')
        case='Förlängd löptid ger tid att ordna finansiering och minskar akut återbetalningsrisk.'
        risk='Skulden kvarstår. Höga finansieringskostnader och framtida förfall kan belasta aktien.'
        known=True
    elif rx(r'företrädesemission|rights issue|share issue|nyemission|övertilldelningsemission|teckningskurs|subscription price|warrant exercise',t):
        kind,direction,score='Emission / kapitalanskaffning','Blandad',65
        oversub=rx(r'övertecknad|oversubscribed',t+' '+body[:2500])
        outcome=rx(r'utfall|outcome|övertecknad|oversubscribed|raising a total|tillförs totalt',t)
        if outcome:score=75 if oversub else 65
        elif rx(r'teckningskurs|subscription price',t):score=50
        amt=amount_near(body,r'emissionslikvid om totalt|total issue proceeds of|emissionslikvid om|gross proceeds of|tillförs totalt|raising a total of')
        if not amt:
            vals=monetary_values(title)
            if len(vals)==1 and outcome:amt=vals[0]
        if amt:
            metrics.update(amount=amt['amount'],currency=amt['currency'],amount_label='Angiven emissionslikvid')
            facts.append('Emissionslikvid: '+fmt_amount(amt)+'.')
            cap=ratio(amt,profile,'marketCap','currency')
            if cap is not None:metrics['market_cap_pct']=cap
        if oversub:facts.append('Emissionen anges vara övertecknad.')
        case='Kapitaltillskott kan minska finansieringsrisken. Överteckning kan indikera efterfrågan.'
        risk='Nya aktier kan späda ut befintliga ägare. Bedöm rabatt, utspädning och kapitalbehov.'
        missing.append('Utspädning och emissionsrabatt behöver kontrolleras.')
        known=True
    elif rx(r'(?:information|informerar|datum|date|calendar|kalender).{0,140}(?:årsstämma|annual general meeting|bokslutskommuniké|year.end report|delårsrapport|interim report)|kallelse till|notice of (?:an )?(?:extraordinary|annual) general meeting|financial calendar|finansiell kalender',t):
        kind,direction,score='Kalender / bolagsstämma','Neutral',15
        case='Meddelandet avser datum eller kallelse, inte publicerade resultatsiffror.'
        risk='Eventuella materiella beslut behöver bedömas separat.'
        facts=[title];known=True
    elif rx(r'bjuder in|invites?.{0,50}(?:presentation|webinar)|investerarpresentation|bolagspresentation|investor conference|investor summit',t):
        kind,direction,score='Investerarevent','Neutral',15
        case='Presentation eller möte; ingen ny ekonomisk effekt fastställd.'
        risk='Eventuella nya prognoser bedöms när de publiceras.';facts=[title];known=True
    elif rx(r'notification of trade|insyns(?:handel|transaktion)|insider transaction|pdmr',t):
        kind,direction,score='Insynsaffär','Oklar',25
        case='Ägartransaktion, inte intäkt eller utgift för bolaget.'
        risk='Kontrollera person, köp eller försäljning, pris och om affären är marknadsmässig.'
        facts=[result.get('summary_sv') or title]
        trade=rx(r'(?:purchased|acquired|bought|sold|köpt|förvärvat|sålt)\s+(?:a total of\s+|totalt\s+)?(\d[\d ,\u00a0]*)\s+(?:shares|aktier).{0,140}?(?:price of|pris om|kurs om)\s*(?:SEK|kr)\s*(\d+(?:[.,]\d+)?)\s*(?:per share|per aktie)',body[:1800])
        if trade:
            count=int(re.sub(r'[ ,\u00a0]','',trade[1]))
            price=float(trade[2].replace(',','.'))
            if count and price:
                value=count*price
                metrics.update(amount=value,currency='SEK',amount_label='Beräknat transaktionsvärde')
                facts.append(f'{count:,} aktier × {price:g} SEK = cirka {value:,.0f} SEK.'.replace(',',' '))
        else:missing.append('Transaktionsvärde kunde inte beräknas entydigt.')
        known=True
    elif rx(r'(?:appoints?|utser|tillsätter).{0,100}(?:ceo|cfo|vd|finanschef)',t):
        kind,direction,score='Ledningsförändring','Neutral',30
        case='Ny ledningsperson; direkt ekonomisk effekt har inte fastställts.'
        risk='Kontrollera skälet till förändringen.';facts=[title];known=True
    elif rx(r'(?:opens?|opening|öppnar).{0,100}(?:nursing home|äldreboende|facility|fabrik|anläggning|store|butik)',t):
        kind,direction,score='Verksamhetsexpansion','Positiv',45
        case='Ny verksamhet kan öka kapacitet och framtida intäkter.'
        risk='Beläggning, investeringskostnad och lönsamhet är inte fastställda.'
        capacity=rx(r'(\d+)\s+(?:residents|apartments|platser|lägenheter)',body[:1600])
        if capacity:facts.append('Angiven kapacitet: '+capacity[1]+' platser/lägenheter.')
        known=True
    elif rx(r'(?:launches|lanserar|introduces|introducerar)\b',t) and not rx(r'launches? (?:a )?(?:share|rights|buyback|study|trial)|lanserar (?:en )?(?:emission|studie)',t):
        kind,direction,score='Produktlansering','Positiv',55
        available=rx(r'available from|available today|now available|finns tillgänglig|finns att köpa|tillgänglig från',body[:3500])
        if available:score=65;facts.append('Produkten anges vara kommersiellt tillgänglig.')
        case='Kommersiell lansering kan skapa ny försäljning.'
        risk='Efterfrågan, marginaler och volymer är ännu okända.'
        known=True
    elif rx(r'(?:patentskydd|patent protection|patent granted|beviljat patent|patent approval)',t):
        kind,direction,score='Patent / immaterialrätt','Positiv',55
        case='Stärkt immaterialrätt kan förbättra konkurrensskydd och framtida kommersiella möjligheter.'
        risk='Patent är inte marknadsgodkännande eller försäljningsintäkt.'
        known=True
    elif rx(r'(?:slutför|completes).{0,60}(?:förvärv|acquisition)',t):
        kind,direction,score='Slutfört förvärv','Blandad',55
        case='Slutfört förvärv kan öka verksamheten och samtidigt medföra integrations- och finansieringsrisk.'
        risk='Köpeskilling, lönsamhet och finansiering behöver vägas samman.'
        novelty='Genomförande av tidigare affär; nyhetens överraskning ej verifierad'
        stake=rx(r'(?:förvärva|acquire)\s+(\d+(?:[.,]\d+)?)\s*(?:procent|percent|per cent|%)\s+(?:av aktierna|of the shares)',body[:2500])
        if stake:facts.append('Förvärvad andel: '+stake[1]+' %.')
        target_rev=amount_near(body,r'förväntas under 20\d{2} omsätta|expected to generate (?:revenue|sales)|expected revenue')
        target_ebit=amount_near(body,r'(?:ett )?ebit om|ebit of|operating profit of')
        paid=amount_near(body,r'(?:köpeskillingen för den förvärvade andelen, motsvarande|purchase price.{0,40}equivalent to)')
        if target_rev:
            facts.append('Angiven förväntad omsättning i förvärvat bolag: '+fmt_amount(target_rev)+'.')
        if target_ebit:
            facts.append('Angivet förväntat EBIT i förvärvat bolag: '+fmt_amount(target_ebit)+'.')
        if paid:facts.append('Angivet kontantbelopp vid tillträde: '+fmt_amount(paid)+'.')
        if rx(r'tilläggsköpeskilling|earn.out',body):facts.append('Ytterligare resultatbaserad köpeskilling kan tillkomma.')
        if not paid:missing.append('Köpeskilling och finansiering behöver kontrolleras.')
        known=True
    elif rx(r'\b(?:ramavtal|framework agreement|letter of intent|avsiktsförklaring|non.binding|icke.bindande)\b',t):
        kind='Avsiktsförklaring' if rx(r'letter of intent|avsiktsförklaring|non.binding|icke.bindande',t) else 'Ramavtal'
        direction,score=('Osäker',40) if kind=='Avsiktsförklaring' else ('Positiv',55)
        case='Möjlig framtida affär; avrop och garanterade intäkter är inte fastställda.'
        risk='Ett takvärde eller en avsiktsförklaring är inte en bindande beställning.'
        known=True
    elif rx(r'(?:erhåller|får|tecknar|ingår|vinner|tilldelas|receives|secures|signs|awarded|wins).{0,120}(?:order|avtal|kontrakt|contract|agreement|beställning)\b',t) and not rx(r'loses|lost|förlorar|uppsägning|terminated|termination',t):
        kind,direction='Order','Positiv'
        amount=contract_amount(title,body)
        years=duration_years(title,body)
        award=bool(rx(r'tilldelas|tilldelats|awarded',t+' '+body[:1000]) and not rx(r'has signed|tecknat|undertecknat|signed contract',body[:1200]))
        recurring=bool(rx(r'uppföljande|follow.on|repeat order|återkommande kund|befintlig(?:a)? kund(?:er)?|existing customer|collaboration with.{0,80}began|samarbetet med.{0,80}inleddes|(?:använt|used).{0,70}(?:flera år|several years)',t+' '+body[:2200]))
        strategic=bool(rx(r'mass production|massproduktion|serieproduktion|fleet deployment|kommersiell volym|industriell serieproduktion',body[:2500]))
        monthly=bool(rx(r'fakturering.{0,80}månadsvis|månadsvis fakturering|monthly invoicing|invoiced monthly|invoicing.{0,80}monthly basis',body[:2500]))
        start=rx(r'(?:commencing|starting|from|från och med|med start|med början|påbörjas)\s+(?:(?:in|i)\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december|januari|februari|mars|maj|juni|juli|augusti|oktober)\s+20\d{2}',body[:2500])
        quick=bool(monthly or rx(r'omgående leverans|omedelbar leverans|delivery will start immediately|deliveries start immediately',body[:2000]))
        near_quarter=bool(rx(r'(?:leverans|delivery).{0,120}(?:fakturering|invoicing).{0,100}(?:första kvartalet|first quarter|Q1)\s+(?:of\s+)?20\d{2}',body[:2000]) and rx(r'20\d{2}',str(item.get('published',''))))
        if near_quarter:
            qyear=rx(r'(?:första kvartalet|first quarter|Q1)\s+(?:of\s+)?(20\d{2})',body[:2000])
            pyear=rx(r'(20\d{2})',str(item.get('published','')))
            near_quarter=bool(qyear and pyear and (int(qyear[1])==int(pyear[1]) or (int(qyear[1])==int(pyear[1])+1 and str(item.get('published',''))[5:7] in ('10','11','12'))))
        late=rx(r'(?:leverans(?:erna)?|deliveries).{0,120}?\b(20\d{2})\b',body[:1800])
        try: pubyear=int(str(item.get('published',''))[:4])
        except ValueError:pubyear=None
        far=bool(late and pubyear and int(late[1])>=pubyear+2 and not quick)
        if amount:
            # Only compare to same-currency financials. An explicitly stated SEK
            # equivalent may be used, but do not infer a rate from other amounts.
            metrics.update(amount=amount['amount'],currency=amount['currency'],amount_label='Angivet ordervärde')
            facts.append('Angivet ordervärde: '+fmt_amount(amount)+'.')
            rev=ratio(amount,profile,'totalRevenue','financialCurrency')
            cap=ratio(amount,profile,'marketCap','currency')
            if rev is not None:metrics['revenue_pct']=rev
            else:missing.append('Jämförbar omsättning i avtalets valuta saknas.')
            if cap is not None:metrics['market_cap_pct']=cap
            if years:
                metrics.update(duration_years=years,annual_amount=round(amount['amount']/years,2))
                facts.append(f'Angiven löptid: {years} år; genomsnittligt avtalsvärde per år: '+fmt_amount(dict(amount=amount['amount']/years,currency=amount['currency']))+'.')
                if rev is not None:metrics['annual_revenue_pct']=round(rev/years,2)
            else:missing.append('Avtalstid eller intäktsfördelning är inte säkert fastställd.')
        else:
            missing.append('Inget entydigt ordervärde identifierat.')
        if recurring:facts.append('Texten indikerar återkommande kund eller befintligt samarbete.')
        if rx(r'befintliga system|existing systems',body[:1600]):
            facts.append('Avtalet avser support eller arbete med befintliga system.')
        if strategic:facts.append('Texten beskriver industriell eller kommersiell uppskalning.')
        if monthly:
            facts.append('Bolaget anger månadsvis fakturering.')
        elif quick:facts.append('Texten anger tidig leveransstart.')
        if award:facts.append('Tilldelningsbesked; definitivt avtalstecknande ej verifierat.')
        material=metrics.get('annual_revenue_pct',metrics.get('revenue_pct'))
        # More sensitivity to material contracts for smaller issuers; no estimated
        # ratio when currency or revenue is missing.
        size=next((points for threshold,points in ((20,25),(10,20),(5,16),(3,12),(1,6),(0.01,3)) if material is not None and material>=threshold),0)
        if far and not years:size=min(size,18)
        visibility=10 if amount and years and monthly else 0
        components={'Affärens bindningsgrad':31 if award else 35,'Ekonomisk storlek':size,
                    'Kundrelation':10 if recurring else 5,'Strategisk betydelse':12 if strategic else 5,
                    'Leverans och risk':5 if far else 12 if quick or near_quarter else 7,
                    'Intäktssynlighet':visibility}
        score=sum(components.values())
        # A concrete award with stated duration, value and billing commencement
        # may be significant, but still is not verified contract signing.
        if award:
            score=min(score,78 if full and not article.get('truncated') and amount and years and monthly and start and material is not None and not prior else 69)
        if prior:score=min(score,69)
        case='Affären kan ge framtida intäkter. Storlek, löptid och kundrelation avgör betydelsen.'
        risk='Ordervärde är inte vinst eller garanterad årsintäkt. Kontrollera marginal och leveransvillkor.'
        if far:risk+=' Leverans ligger längre fram i tiden.'
        if rx(r'no guaranteed (?:volume|value|orders)|no minimum (?:purchase|volume)|utan garanterad volym|inga garanterade (?:volymer|beställningar)',body):
            score=min(score,55);risk+=' Garanterad volym saknas.'
        if rx(r'non.binding|icke.bindande|subject to (?:contract signing|final agreement|approval|appeal)|villkorat av|förutsatt att|överprövning pågår',body[:2500]):
            score=min(score,55)
        if score != sum(components.values()):
            components['Riskjustering']=score-sum(components.values())
        known=True
    elif rx(r'(?:strategiskt samarbete|strategic partnership|collaboration|kundsamarbete|gemensam utveckling|joint development)',t):
        kind,direction,score='Samarbete','Positiv',50
        case='Samarbete kan stödja framtida affärer men är inte samma sak som en order.'
        risk='Bindande intäkter och kommersiella villkor behöver verifieras.'
        known=True
    # Retain established rules for other events, but replace generic body-only
    # classifications with an explicit unclassified state rather than a false fact.
    elif kind!='Övrigt' and score is not None and not str(result.get('summary_sv','')).startswith('Möjlig nyhetstyp:'):
        known=True
    else:
        kind,direction,score='Ej klassificerad','Oklar',None
        case='Ingen säker händelsetyp identifierad automatiskt.'
        risk='Läs originalet. Nyheten kan vara viktig även om reglerna inte känner igen den.'
        missing.append('Händelsetyp behöver manuell granskning.')
    if not facts and known:facts=[title]
    evidence_rows=evidence(body,[r'ordervärde|avtalsvärde|contract value|order value|purchase price|köpeskillingen|överskottskapital|excess capital|emissionslikvid|issue proceeds',
                                  r'leverans|deliveries|fakturering|månadsvis|avtalstid|duration|maturity|ränta|interest rate|löptid',
                                  r'primär.*effektmått|primary endpoint|approved|godkänt|aktier|shares|tillgänglig|available'])
    if item.get('source')=='TED':
        return dict(result,analysis_version='4.0',decision_facts=[item.get('procurement_text',title)],decision_missing=['Avtalstecknande och leverantörens faktiska andel behöver verifieras.'],decision_metrics={},decision_evidence=[],decision_novelty='Tilldelningsbesked',decision_basis='Strukturerad upphandlingsinformation',potential_label='Intressant – inväntar bekräftelse')
    if full and article.get('truncated'):
        missing.append('Artikeltexten har kapats vid längdgränsen.')
    if not full:
        missing.insert(0,'Originaltext inte tillräckligt tillgänglig; endast preliminär rubrikbedömning.')
        # Retain significance estimate separately from the executable alert gate.
        direction='Osäker' if direction not in ('Neutral','Oklar') else direction
    confidence='Medel' if full and known else 'Låg'
    if full and known and (metrics or direction=='Neutral') and not missing:confidence='Hög'
    # No certainty about price movement; only verified directional materiality.
    signal=('VAKTA' if direction=='Positiv' else 'BEAR – VAKTA') if full and not article.get('truncated') and direction in ('Positiv','Negativ') and score is not None and score>=70 else 'AVVAKTA'
    potential='Hög betydelse – riktad bevakning' if signal!='AVVAKTA' else 'Viktig – blandad eller ej bekräftad riktning' if score is not None and score>=70 else 'Intressant – följ kursreaktion' if score is not None and score>=50 else 'Manuell granskning' if score is None else 'Begränsad identifierad betydelse'
    if score is not None:score=max(0,min(100,score))
    return dict(result,analysis_version='4.0',news_type=kind,direction=direction,news_score=score,
                confidence=confidence,importance='Hög' if (score or 0)>=70 else 'Medel' if (score or 0)>=50 else 'Ej bedömd' if score is None else 'Låg',
                analysis_signal=signal,summary_sv=' '.join(facts) if facts else title,economic_case=case,risk=risk,
                surprise=novelty,decision_facts=facts,decision_missing=list(dict.fromkeys(missing)),decision_metrics=metrics,
                decision_evidence=evidence_rows,decision_novelty=novelty,decision_basis='Hämtad artikeltext' if full else 'Rubrik / begränsad text',
                potential_label=potential,score_components=components)


# 4.1 extends the frozen 4.0 assessment; no price or volume inputs.
def _report_pair(body, label):
    n=r'([+\-−–]?\s*\d+(?:[.,]\d+)?)'
    unit=r'(?:MSEK|MEUR|MUSD|miljoner(?: kronor| SEK)?|million(?: SEK| EUR| USD)?)'
    m=rx(label+r'\s+(?:uppgick till|amounted to|was|were|totalled|totaled|var)\s+(?:SEK |EUR |USD )?'+n+r'\s*'+unit+r'\s*\(\s*'+n+r'\s*(?:'+unit+r')?\s*\)',body)
    if not m:return None
    def num(x):return float(x.replace('−','-').replace('–','-').replace(' ','').replace(',','.'))
    return tuple(num(x) for x in m.groups()[-2:])


def assess_v41(item,article,profile,legacy):
    """News materiality only; preserve v4.0 and its safety/alert contract."""
    base=assess_v4(item,article,profile,legacy)
    out=dict(base,analysis_version='4.1')
    title=item.get('title','')
    body=clean_text(article.get('text','')) if article.get('status')=='ok' else ''
    if (item.get('source')=='TED' or len(body)<=len(title)+35 or article.get('truncated')
        or base.get('news_type')=='Extern analys' or base.get('direction')=='Negativ'
        or base.get('news_type') in ('Emission / kapitalanskaffning','Finansiell kris','Kapitalbrist / kontrollstämma','Vinstvarning','Order','Ramavtal','Avsiktsförklaring','Skuldfinansiering')):
        return out
    # Positive claims are not a substitute for quantified operating evidence.
    risk_flag=rx(r'akut likviditetsbrist|ansträngd likviditet|material uncertainty related to going concern|severe liquidity constraints|väsentlig osäkerhet.{0,80}fortsatt drift|withdraws guidance|sänker prognosen|lowers guidance|profit warning|vinstvarning',body[:6000])
    if risk_flag:return out
    facts=[]; points={}; gaps=[]; kind=None; side='Positiv'; impact=''; risk=''
    if base.get('news_type')=='Rapport' or rx(r'publicerar.{0,50}(?:delårsrapport|kvartalsrapport|bokslutskommuniké)|(?:publishes|reports).{0,50}(?:interim report|quarterly report|year.end report)',title):
        # Restrict to the initial current-quarter section, not mixed YTD periods.
        section=body[:4200]
        boundary=rx(r'\b(?:SEX MÅNADER|SIX MONTHS|NIO MÅNADER|NINE MONTHS|JANUARI–SEPTEMBER|JANUARY–SEPTEMBER|FÖRSTA HALVÅRET|FIRST HALF)\b',section)
        if boundary and boundary.start()>len(title)+40:section=section[:boundary.start()]
        growth=rx(r'(?:nettoomsättningen|net sales|revenue)\s+(?:ökade med|increased by|grew by)\s+(\d+(?:[.,]\d+)?)\s*(?:procent|percent|per cent|%)',section)
        g=float(growth[1].replace(',','.')) if growth else None
        ebitda=_report_pair(section,r'\bEBITDA')
        cash=_report_pair(section,r'(?:det operativa kassaflödet|operativt kassaflöde|operating cash flow|cash flow from operating activities)')
        ebit=_report_pair(section,r'(?:rörelseresultatet|operating profit(?:/loss)?|EBIT(?!DA))')
        # Require growth plus at least one independently quantified turnaround.
        if g is not None and g>=15 and ((ebitda and ebitda[0]>0>ebitda[1]) or (cash and cash[0]>0>cash[1]) or (ebit and ebit[0]>0>ebit[1])):
            kind='Rapport – förbättrat resultat'
            points={'Verifierad rapport':35,'Omsättningstillväxt':20 if g>=30 else 12}
            facts.append(f'Nettoomsättningen ökade {g:g} %.')
            for label,pair,weight in [('EBITDA',ebitda,15),('Operativt kassaflöde',cash,12),('Rörelseresultat',ebit,10)]:
                if pair:
                    current,previous=pair
                    facts.append(f'{label}: {current:g} mot {previous:g} miljoner enligt rapporten.')
                    if current>0>previous:points[label]=weight
                    elif current>previous and label=='Rörelseresultat':points[label]=5
                    elif current<previous:points[label]=-10
            if (ebitda and ebitda[0]<0) or (cash and cash[0]<0):points['Kvarstående förlust eller kassaflödesrisk']=-10
            impact='Tillväxt tillsammans med förbättrad lönsamhet eller kassaflöde kan förändra bolagets ekonomiska utsikter.'
            risk='Jämför med konsensus, engångsposter, finansiering och kvarstående förluster. Hög tillväxt är inte en garanti för kursuppgång.'
            gaps=['Marknadens förväntningar och uthålligheten i förbättringen är inte verifierade.']
    elif base.get('news_type')=='Produktlansering':
        available=rx(r'available from|available today|now available|finns tillgänglig|finns att köpa|tillgänglig från',body[:3500])
        next_gen=rx(r'nästa generation|next generation|next-generation|flaggskepp|flagship',title+' '+body[:1200])
        channel=rx(r'Amazon|PlayStation Store|Steam|App Store|Google Play|återförsäljare|retailers|distributors',body[:3000])
        # Do not reward demos, previews, future launches or noncommercial pilots.
        excluded=rx(r'\b(?:demo|prototype|prototyp|pilotprojekt|pilot program|pre.order|förhandsbokning|coming soon|lanseras nästa år)\b',title)
        if available and next_gen and channel and not excluded:
            kind='Kommersiell produktlansering'
            points={'Kommersiellt tillgänglig produkt':55,'Ny generation eller flaggskepp':10,'Etablerad distributionskanal':10}
            facts=['Ny generation eller flaggskeppsprodukt anges vara tillgänglig för försäljning via en etablerad kanal.']
            impact='En kommersiellt tillgänglig nyckelprodukt kan skapa nya intäkter och förnya efterfrågan.'
            risk='Försäljning, marginal, marknadsandel och faktiskt kundintresse är ännu inte verifierade.'
            gaps=['Inga verifierade försäljningsvolymer eller intäktsprognoser.']
    elif rx(r'positivt mottagande|positive reception|strong reception|försäljningslist|sales ranking|top sellers',title):
        flagship=rx(r'flaggskepp|flagship',body[:2500])
        launched=rx(r'lanserades|has launched|was launched|released globally',body[:2000])
        ranks=rx(r'(?:höga|framträdande|ledande|top|high|leading).{0,65}(?:placeringar|rankings|försäljningslist|sales charts|sales rankings)|top sellers',body[:4500])
        review_count=rx(r'(\d+)\s+(?:professionella recensioner|professional reviews|critic reviews)',body[:4500])
        rating=rx(r'(?:kritikerbetyg|critic score|average rating).{0,45}?(\d{2})\s*(?:av|out of|/)\s*100',body[:4500])
        if flagship and launched and ranks and review_count and int(review_count[1])>=10 and rating and int(rating[1])>=70:
            kind='Kommersiell milstolpe'
            points={'Lanserat flaggskepp':40,'Kvantifierat kritikermottagande':15,'Rapporterade försäljningslistor':15}
            facts=[f'Bolaget rapporterar {review_count[1]} professionella recensioner och betyg {rating[1]}/100 samt framträdande försäljningslisteplaceringar.']
            impact='Mottagande och listplaceringar kan vara tidiga tecken på kommersiell efterfrågan.'
            risk='Listplacering är inte verifierad omsättning eller vinst. Utfallet och varaktigheten är okända.'
            gaps=['Faktiska försäljningsvolymer, intäkter och bolagets andel saknas.']
    if kind is None:return out
    score=max(0,min(90,sum(points.values())))
    # A revision of already announced information must not create a high alert.
    if base.get('decision_novelty','').startswith('Tidigare aviserad'):
        score=min(score,69)
    signal='VAKTA' if score>=70 else 'AVVAKTA'
    out.update(news_type=kind,direction=side,news_score=score,analysis_signal=signal,
        importance='Hög' if score>=70 else 'Medel',confidence='Medel',summary_sv=' '.join(facts),
        economic_case=impact,risk=risk,decision_facts=facts,decision_missing=gaps,
        decision_evidence=evidence(body,[r'nettoomsättningen|net sales|EBITDA|kassaflöde|cash flow',r'available|tillgänglig|recension|reviews|försäljningslist|sales rankings']),
        potential_label='Hög betydelse – riktad bevakning' if signal=='VAKTA' else 'Intressant – följ kursreaktion',
        score_components=points)
    return out


def assess_v42(item, article, profile, legacy):
    """Experimental commercial catalyst adjustment; never uses momentum."""
    base = assess_v41(item, article, profile, legacy)
    score = base.get('news_score')
    out = dict(base, analysis_version='4.2', base_news_score=score,
               catalyst_bonus=0, catalyst_components={})
    title = item.get('title','')
    body = clean_text(article.get('text','')) if article.get('status') == 'ok' else ''
    kind = base.get('news_type')
    if (item.get('source') == 'TED' or len(body) <= len(title)+35 or article.get('truncated')
        or base.get('direction') != 'Positiv' or base.get('confidence') not in ('Medel','Hög')
        or not positive_number(score) or not 50 <= score < 65
        or kind not in ('Order','Produktlansering')
        or base.get('decision_novelty','').startswith('Tidigare aviserad')):
        return out
    # Limit to event-specific text, excluding corporate boilerplate.
    event = re.split(r'\b(?:About (?:the company|[A-Z])|Om (?:bolaget|[A-Z])|För ytterligare information|For more information)\b',body,maxsplit=1)[0][:3500]
    if rx(r'non.binding|icke.bindande|avsiktsförklaring|letter of intent|subject to (?:contract signing|final agreement|approval|appeal)|villkorat av|förutsatt att|överprövning|no guaranteed (?:volume|value|orders)|no minimum (?:purchase|volume)|utan garanterad volym|inga garanterade (?:volymer|beställningar)|akut likviditetsbrist|severe liquidity constraints|going concern|vinstvarning|profit warning|withdraws guidance|sänker prognosen|previously announced|som tidigare kommunicerats|\b(?:demo|prototype|prototyp|pilotprojekt|pilot program|pre.order|förhandsbokning)\b',event):
        return out
    if (base.get('score_components') or {}).get('Riskjustering',0) < 0:
        return out
    points = {}
    patterns = []
    def add(label,weight,pattern):
        points[label]=weight
        patterns.append(pattern)
    if kind == 'Order':
        signed=r'entered into an? (?:[\w-]+ ){0,6}agreement|has signed|signed an agreement|signs? .{0,100}agreement|tecknat|ingått (?:ett )?avtal|tecknar .{0,80}avtal'
        if not rx(signed,event):
            return out
        reference=r'(?:one of the largest|en av de största).{0,100}(?:health systems|healthcare|providers?|customers?|retailers?|sjukvård|vårdgivare|kunder|återförsäljare)'
        application=r'will (?:initially )?(?:support|provide|deliver)|ska (?:initialt )?(?:stödja|leverera|tillhandahålla)'
        if rx(reference,event) and rx(application,event):
            add('Betydande kundreferens',8,reference)
            expansion=r'potential to expand into|exploring remote therapeutic monitoring|möjlighet att utöka .{0,100}|undersöker .{0,100}(?:ytterligare|utökad)'
            if rx(expansion,event):
                add('Möjlig konkret merförsäljning (ej säkrad)',5,expansion)
        channel=r'import(?:er)? agreement|distribution agreement|importavtal|distributionsavtal'
        execution=r'will import|will distribute|ska importera|ska distribuera'
        geography=r'expanding its presence|expand its presence|entering the .{0,60}market|expanding into|etablera sig på|utöka sin närvaro|expandera på'
        if rx(channel,event) and rx(execution,event):
            add('Avtalad distributionskanal',8,execution)
            if rx(geography,event):
                add('Geografisk expansion',5,geography)
    else:
        launch=r'lanserar i dag|lanserar idag|launches today|launched today|now available|finns tillgänglig'
        integration=r'integrerat med|integrerad med|integrated with|integrated into'
        actual_use=r'kan delta direkt|can participate directly|första tävlingen genomförs|first competition will take place|available today'
        scale=r'året runt|year.round|flera produkter|more products|flera sporter|olika sporter|skilda sporter|multiple sports|different sports|säsongsspel|season.long'
        if rx(launch,event) and rx(integration,event) and rx(actual_use,event):
            add('Lanserad produkt i befintlig kanal',8,integration)
            if rx(scale,event):
                add('Skalbar eller återkommande användning',5,scale)
    if not points:
        return out
    # Small market cap is only an amplifier, not evidence of liquidity.
    cap=profile.get('marketCap')
    if positive_number(cap) and str(profile.get('currency','')).upper()=='SEK' and cap<=100_000_000:
        points['Litet börsvärde (möjlig kurskänslighet)']=5
    bonus=min(69-score,sum(points.values()))
    components=dict(base.get('score_components') or {'Nyhetsbedömning 4.1':score})
    components.update(points)
    if bonus != sum(points.values()):
        components['Tak för obekräftad ekonomisk effekt']=bonus-sum(points.values())
    risk=base.get('risk','')+' Strategisk möjlighet är inte garanterad försäljning. Kontrollera spread, likviditet och finansieringsrisk.'
    if rx(r'newly established|nystartad|nyetablerad',event):
        risk+=' Motparten beskrivs som nystartad.'
    gaps=list(base.get('decision_missing') or [])
    gaps.append('Kortsiktig kurspotential och framtida intäkter är inte verifierade.')
    out.update(news_score=score+bonus,catalyst_bonus=bonus,catalyst_components=points,
               score_components=components,importance='Medel',analysis_signal='AVVAKTA',
               potential_label='Kommersiell kurstrigger – förhandsbevakning',
               economic_case=base.get('economic_case','')+' Möjlig strategisk tillväxt genom '+', '.join(k.lower() for k in points if not k.startswith('Litet börsvärde'))+'.',
               risk=risk,decision_missing=gaps,
               decision_evidence=list(dict.fromkeys((base.get('decision_evidence') or [])+evidence(event,patterns))))
    return out
