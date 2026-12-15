"""4.7: second-pass bilingual materiality rules, independent of price reactions."""
import re
import math
from analysis_v4 import amount_near, monetary_values, fmt_amount

VERSION='4.7'
def has(p,t): return bool(re.search(p,t,re.I))
def match(p,t): return re.search(p,t,re.I)
def event_text(item):
    raw=' '.join(str(item.get('article_text') or '').split())
    return re.split(r'\b(?:för ytterligare information|for further information|for more information|kontakter|about the company|om bolaget)\b',raw,maxsplit=1,flags=re.I)[0][:6500]
def numeric(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def pct(x): return f'{x:+.1f} %'
def pair_pct(a,b): return 100*(a/b-1) if b>0 else None
def amount_ratio(a,p,key,cur):
    v=p.get(key)
    return 100*a['amount']/v if a and a['currency']==str(p.get(cur,'')).upper() and numeric(v) and v>0 else None

def assess_v47(item):
    """Only override unclear/low or explicitly misclassified events. Never infer from subsequent prices."""
    title=str(item.get('title') or '')
    body=event_text(item)
    profile=item.get('company_profile') or {}
    old=item.get('news_score')
    kind=item.get('news_type')
    if item.get('source')=='TED' or kind=='Extern analys': return item
    if item.get('article_status')!='ok' or len(body)<=len(title)+35 or item.get('decision_basis')!='Hämtad artikeltext' or any('kapats' in str(x) for x in item.get('decision_missing',[])):
        if old is None: item['review_v47']='Originaltext saknas eller är ofullständig'
        return item
    if numeric(old) and old>=70 and kind!='Order': return item
    if kind in ('Löpande återköp','Återköpsprogram','Kalender / bolagsstämma','Investerarevent','Insynsaffär'): return item
    unknown=old is None or kind=='Ej klassificerad'
    def set_result(kind,side,score,facts,impact,risk,metrics=None,trigger=True,confidence='Medel'):
        # Replace obsolete classification and keep prior score for audit, not for averaging.
        item['classifier_v47']=dict(version=VERSION,previous_score=old,previous_kind=item.get('news_type'),
                                    rule=kind,concrete=trigger)
        item.update(news_type=kind,direction=side,news_score=score,confidence=confidence,
                    importance='Hög' if score>=70 else 'Medel' if score>=50 else 'Låg',
                    analysis_signal=('VAKTA' if side=='Positiv' else 'BEAR – VAKTA') if score>=70 and side in ('Positiv','Negativ') and confidence!='Låg' else 'AVVAKTA',
                    potential_label='Riktad nyhetsbevakning' if score>=70 and side in ('Positiv','Negativ') else 'Förhandsbevakning' if score>=50 else 'Begränsad identifierad betydelse',
                    decision_facts=facts,summary_sv=' '.join(facts),economic_case=impact,risk=risk,
                    decision_missing=['Marknadens förväntningar och faktisk kurspåverkan är inte verifierade.'],
                    decision_metrics=metrics or {},decision_evidence=[],
                    score_components={'4.7: '+kind:score},decision_novelty='Ny information; tidigare förväntningar ej verifierade',
                    catalyst_bonus=0)
        item.pop('review_v47',None)
        return item

    # Financial reversals precede positive language about strategy or partnerships.
    targets=r'finansiella mål|resultatmål|financial targets|earnings targets|guidance|resultatprognos'
    dropped=r'inte längre tillämpa|slopar|slopat|drar tillbaka|återkallar|discontinue|withdraw(?:s|n)?|abandon(?:s|ed)?'
    if has(targets,title) and has(dropped,body) and has(r'beslutat|beslutar|decided|withdraws|slopar|drar tillbaka',body):
        a=amount_near(body,r'\bEBIT\b(?:\s+(?:på minst|of at least|på|of|om))?')
        facts=['Bolaget har beslutat att inte längre tillämpa tidigare finansiellt mål.']
        if a: facts.append('Tidigare angivet EBIT-mål: '+fmt_amount(a)+'.')
        if has(r'inte fastställa några nya|not to establish any new|no new financial targets',body): facts.append('Inga nya finansiella mål fastställs nu.')
        return set_result('Slopat finansiellt mål','Negativ',80,facts,'Lägre visibilitet kring framtida resultat; ett borttaget mål är inte en kvantifierad vinstvarning för innevarande kvartal.','Målet kan redan ha varit ifrågasatt eller långsiktigt; faktisk resultateffekt och förväntningar okända.')
    if has(targets,title) and has(r'sänker|sänkt|reviderar ned|lowers|reduces|cuts|revises downward',title) and has(r'EBIT|EBITDA|resultat|profit|earnings',body):
        return set_result('Sänkt finansiellt mål','Negativ',72,[title],'Försämrat uttryckligt resultatmål.','Skilj långsiktigt mål från kortsiktig prognos och tidigare förväntningar.')
    # Corrections and profit deterioration: do not infer magnitude from arbitrary amounts.
    if has(r'finansiell uppdatering|financial update|trading update|resultaträttelse|rättar tidigare rapporterat resultat|corrects previously reported',title):
        neg=has(r'(?:EBITDA|EBIT|rörelseresultat|operating profit).{0,95}(?:lägre|lower|decrease|decline|minsk)',body)
        correction=has(r'rättar|rättelse|correct(?:s|ion|ing)?|restatement',body)
        if neg and correction and has(r'föregående år|prior year|previous year|last year',body):
            return set_result('Negativ resultat- och rättelseuppdatering','Negativ',80,[title,'Bolaget beskriver lägre resultat än jämförelseperioden och rättar tidigare rapporterade siffror.'],'Svagare lönsamhetsutsikter och ökad osäkerhet kring rapporterade siffror.','Preliminära siffror; rättelsens effekt på kassa, kapital och förväntningar måste bedömas separat.')
        if neg:
            return set_result('Negativ finansiell uppdatering','Negativ',65,[title],'Bolaget beskriver försämrat resultat.','Jämför med konsensus och verifiera period samt engångsposter.')
    # Property acquisitions: purchase consideration is capital invested, NOT revenue.
    if has(r'fastighet|property|real estate',title) and has(r'förvärvar|förvärvat|acquires|acquired|acquisition',title) and has(r'real estate|fastighet',str(profile.get('industry',''))):
        noi=amount_near(body,r'(?:(?:årliga|initiala|initial|annual)\s+){0,3}(?:driftnettot?|net operating income)(?:\s+\d{4})?(?:\s+(?:bedöms|beräknas|is expected|expected|estimated|uppgå|to amount|to be|of|till|cirka|approximately|about))*')
        cap_ratio=amount_ratio(noi,profile,'marketCap','currency')
        facts=[title,'Förvärvsbeloppet är en investering, inte orderingång.']
        if noi: facts.append('Angivet driftnetto: '+fmt_amount(noi)+'.')
        if cap_ratio is not None: facts.append(f'Driftnetto motsvarar cirka {cap_ratio:.2f} % av börsvärdet före ränta och skatt.')
        return set_result('Fastighetsförvärv','Positiv',62 if cap_ratio is not None and cap_ratio>=1 else 52 if noi else 45,facts,'Hyresintäkter och driftnetto kan ge långsiktigt bidrag.','Finansiering, avkastningskrav, tillträde, ränta och nettobidrag måste bedömas; köpeskillingen är inte vinst.',trigger=False)
    # Quantified quarterly reports: first comparable pair for each distinct metric.
    # Require explicit period context and multiple independent improvements, not adjectives.
    if has(r'delårsrapport|interim report|kvartalsrapport|quarterly report|bokslutskommuniké|year.end report',title):
        amount=r'[-−]?\d+(?:[ ,\u00a0]\d{3})*(?:[.,]\d+)?'
        def parse(v):
            v=v.replace('−','-').replace(' ','').replace('\u00a0','')
            if ',' in v and '.' in v: v=v.replace(',','')
            elif re.fullmatch(r'-?\d{1,3}(?:,\d{3})+',v):v=v.replace(',','')
            else:v=v.replace(',','.')
            return float(v)
        def pair(label):
            pat=label+r'\s+(?:(?:increased|decreased|ökade|minskade).{0,55}?)?(?:amounted to|uppgick till|was|were|improved to|förbättrades till)?\s*(?:SEK|MSEK|KSEK|TSEK|MEUR|Mkr|Tkr)?\s*('+amount+r')\s*(?:million|miljoner|MSEK|Mkr|KSEK|TSEK|Tkr|SEK)?\s*\(\s*('+amount+r')\s*\)'
            q=match(pat,body[:4200])
            return (parse(q[1]),parse(q[2])) if q else None
        sales=pair(r'(?:net sales|nettoomsättningen|nettoomsättning)')
        profit=pair(r'(?:adjusted EBITA|justerad EBITA|EBITDA|EBITA|rörelseresultat(?:et)?|operating profit(?:/loss)?)')
        cash=pair(r'(?:operating cash flow|cash flow from operating activities|kassaflöde(?:t)? från den löpande verksamheten)')
        same=has(r'corresponding quarter|same quarter last year|figures in brackets refer|föregående års|motsvarande kvartal|jämförelseperiod|jämfört med samma',body)
        if same and sales and profit and cash and sales[1]>0:
            growth=pair_pct(*sales)
            turn=profit[0]>0>profit[1]
            better=profit[0]>0 and profit[1]>0 and pair_pct(*profit)>=15
            cash_better=cash[0]>0 and cash[0]>cash[1]
            if growth>=10 and (turn or better) and cash_better:
                return set_result('Rapport – flera finansiella förbättringar','Positiv',72 if turn else 70,[title,f'Rapporterad omsättning mot jämförelseperiod: {growth:+.1f} %.','Positivt förbättrat resultatmått och förbättrat positivt operativt kassaflöde.'],'Samtidig förbättring av intäkter, resultat och kassaflöde.','Konsensus, engångsposter och resultatmått måste verifieras; historisk tillväxt är inte en resultatöverraskning i sig.')
    if has(targets,title) and has(r'nya finansiella mål|new financial targets|raises financial targets|höjer finansiella mål',title) and has(r'beslutat|fastställt|adopted|approved|decided',body) and has(r'EBIT|rörelseresultat|operating profit',body):
        return set_result('Nya finansiella mål','Positiv',55,[title,'Nya långsiktiga finansiella mål har antagits.'],'Kan förändra långsiktiga tillväxt- och lönsamhetsförväntningar.','Mål är inte prognos eller uppnådda resultat; jämför tidigare mål, tidshorisont, förvärvsbehov och skuldsättning.',trigger=False)
    if unknown and has(r'första patienten.{0,30}doserad|first patient.{0,30}dosed',title) and has(r'fas\s*(?:II|2)|phase\s*(?:II|2)',body) and has(r'har doserats|has been dosed|was dosed|first patient dosed|första patienten doserad',body):
        return set_result('Klinisk milstolpe – första patient','Positiv',55,[title,'Första patienten har doserats i ett kliniskt utvecklingssteg.'],'Visar att studien gått in i nästa fas.','Inte effektdata eller regulatoriskt godkännande; resultat, finansiering och tidsplan återstår.',trigger=False)
    if unknown and has(r'uppnått|uppnår|achieves|achieved',title) and has(r'prestandamål|performance targets|teknisk milstolpe|technical milestone',title) and has(r'fysisk.{0,30}test|physical testing|validated|verifierat',body):
        return set_result('Teknisk milstolpe','Positiv',55,[title,'Bolaget beskriver verifierad teknisk prestanda.'],'Utvecklingsrisk kan minska.','Teknisk verifiering är inte kommersiell försäljning; kvarstående utveckling, finansiering och industrialisering kan vara väsentliga.',trigger=False)
    # A designation is not drug approval or guaranteed sales.
    if has(r'särläkemedelsstatus|orphan (?:drug|medicinal product) designation',title):
        granted=has(r'(?:beviljat|beviljas|granted|has granted|receives|erhåller)',body)
        not_yet=has(r'(?:ansöker om|ansökt om|applies for|application for|seeks|intends to seek|planerar att ansöka)',title)
        if granted and not not_yet and not has(r'avslag|rejected|denied|withdrawn|återkallad',title):
            first=has(r'första särläkemedelsstatus|first orphan (?:drug|medicinal product) designation',body)
            return set_result('Regulatorisk milstolpe – särläkemedel','Positiv',66 if first else 60,
                              [title,'Särläkemedelsstatus har beviljats.']+(['Bolaget uppger att detta är första sådana status för indikationen i området.'] if first else []),
                              'Regulatoriska utvecklingsförmåner och möjlig framtida marknadsexklusivitet efter ett eventuellt godkännande.',
                              'Inte ett marknadsgodkännande; klinisk effekt, finansiering och kommersialisering återstår.')
        if not_yet: return set_result('Regulatorisk ansökan','Osäker',40,[title],'Ansökan är ett utvecklingssteg, inte ett beslut.','Utfallet är okänt.',trigger=False)
    if has(r'FDA|EMA|läkemedelsmyndighet|regulatory',title) and has(r'marknadsgodkännande|marketing authori[sz]ation|FDA approval|FDA approves',title) and has(r'beviljat|godkänt|granted|approved',body) and not has(r'ansökan|application|seeks|recommendation|rekommendation|conditional|villkor',title):
        return set_result('Regulatoriskt marknadsgodkännande','Positiv',78,[title],'Möjlig kommersiell lansering enligt godkännandets faktiska villkor.','Kontrollera indikation, licensrättigheter, prissättning och lanseringskostnader.')
    # Monthly revenue: require year-on-year comparison; never mistake MoM for YoY.
    if has(r'nettoomsättning|net sales|net revenue|monthly revenue',title) and has(r'januari|februari|mars|april|maj|juni|juli|augusti|september|oktober|november|december|january|february|march|may|june|july|august|october|november|december',title):
        yoy=match(r'(?:ökning|increase|minskning|decrease|decline)(?: med| of| by| om)?\s*(\d+(?:[.,]\d+)?)\s*(?:%|procent|percent)(?:\s+)?(?:jämfört med|compared (?:with|to)|mot)\s*(?:[a-zåäö]+\s+)?(?:föregående år|previous year|last year|prior year|samma (?:månad|period) föregående år)',body)
        change=None
        if yoy:
            change=float(yoy[1].replace(',','.'))*(-1 if has(r'minskning|decrease|decline',yoy[0]) else 1)
        if change is None:
            coordinated=match(r'(ökning|increase|minskning|decrease|decline).{0,95}?(?:och med|and by|and of)\s*(\d+(?:[.,]\d+)?)\s*(?:%|procent|percent)\s*(?:jämfört med|compared (?:with|to))\s*(?:[a-zåäö]+\s+)?(?:föregående år|previous year|last year|prior year)',body)
            if coordinated:
                change=float(coordinated[2].replace(',','.'))*(-1 if has(r'minskning|decrease|decline',coordinated[1]) else 1)
        # Match explicitly comparable period with sign, not unrelated table rows.
        cumulative=match(r'(?:januari[-–]november|january[-–]november|januari[-–][a-zåäö]+|january[-–][a-z]+).{0,160}?(?:minskning|decrease|decline|ökning|increase)(?: om| med| of| by)?\s*(\d+(?:[.,]\d+)?)\s*(?:%|procent|percent)',body)
        cum=None
        if cumulative: cum=float(cumulative[1].replace(',','.'))*(-1 if has(r'minskning|decrease|decline',cumulative[0]) else 1)
        # explicit negative workday-adjusted comparison is separate
        adjusted=match(r'(?:arbetsdag|working day).{0,100}?(?:minskning|decrease|decline)(?: med| of| by)?\s*(\d+(?:[.,]\d+)?)\s*(?:%|procent|percent)',body)
        record=has(r'högsta månadsomsättningen|högsta nettoomsättning|highest monthly (?:revenue|net sales)|record monthly',body)
        if change is not None and change>=20:
            return set_result('Månadsomsättning – tillväxt','Positiv',min(69,60+(6 if change>=50 else 0)+(3 if record else 0)),[title,'Rapporterad tillväxt mot föregående år: '+pct(change)+'.']+(['Ny rekordnivå enligt bolaget.'] if record else []),'Stark intäktstillväxt, men inte samma sak som vinsttillväxt.','Kontrollera marginaler, säsong, engångseffekter och föregående jämförelsebas.')
        if (change is not None and change<=-5) or (cum is not None and cum<=-5) or adjusted:
            facts=[title]
            if change is not None: facts.append('Rapporterad förändring mot föregående år: '+pct(change)+'.')
            if cum is not None: facts.append('Rapporterad ackumulerad förändring: '+pct(cum)+'.')
            if adjusted: facts.append('Arbetsdagsjusterad minskning enligt bolaget: '+adjusted[1]+' %.')
            return set_result('Månadsomsättning – svag utveckling','Negativ',62 if cum is not None and cum<=-5 else 58,facts,'Svagare intäktsutveckling kan påverka resultatförväntningar.','Omsättning är preliminär; marginaler, kalendereffekter och engångsposter kan påverka.')
        if unknown: return set_result('Månadsomsättning','Oklar',40,[title],'Månadsrapport utan entydigt verifierad större förändring.','Jämförelseperiod och lönsamhet behöver kontrolleras.',trigger=False,confidence='Låg')
    # Cost reduction only when an actual annual NET saving is stated.
    if has(r'produktionsflytt|production relocation|kostnadsbesparing|cost savings|effektivisering|restructuring|omstrukturering',title):
        a=amount_near(body,r'(?:årlig nettobesparing|årliga nettobesparingar|annual net savings|annual cost savings|årliga kostnadsbesparingar)')
        if a:
            rev=amount_ratio(a,profile,'totalRevenue','financialCurrency')
            margin=profile.get('operatingMargins')
            comparable=rev is not None and numeric(margin)
            profit_ratio=rev/abs(margin) /100 if comparable and abs(margin)>0.01 else None
            score=64 if rev is not None and rev>=1 and (profit_ratio is not None and profit_ratio>=.2 or rev>=2) else 55
            facts=[title,'Angiven årlig besparing: '+fmt_amount(a)+'.']
            if rev is not None: facts.append(f'Motsvarar {rev:.1f} % av rapporterad årsomsättning.')
            if profit_ratio is not None: facts.append(f'Motsvarar cirka {profit_ratio*100:.0f} % av absolut uppskattat rörelseresultat (omsättning × marginal).')
            return set_result('Kostnadsbesparing','Positiv',score,facts,'Återkommande kostnadsminskning kan förbättra rörelseresultatet; full effekt är inte verifierad.','Besparingar kan vara tidigare aviserade, framtida eller motverkas av omställningskostnader.',dict(amount=a['amount'],currency=a['currency'],amount_label='Årlig besparing'))
    if has(r'studie|study|clinical trial|klinisk',body) and has(r'positiva? (?:slutresultat|resultat)|positive (?:final |topline )?results',title):
        if has(r'primary endpoint.{0,60}(?:not met|failed)|primära effektmåttet.{0,60}(?:uppnåddes inte|nåddes inte)',body):
            return set_result('Klinisk studie – blandat utfall','Blandad',65,[title],'Positiva formuleringar men primärt effektmått anges inte uppnått.','Fullständig klinisk granskning krävs.',trigger=False)
        prior=has(r'bekräftar.{0,70}tidigare|confirms? the previously reported|consistent with the topline results',body)
        return set_result('Kliniska studieresultat','Positiv',58 if prior else 66,[title]+(['Slutanalysen bekräftar tidigare rapporterade resultat.'] if prior else []),'Utvecklingsdata kan stödja nästa regulatoriska eller kommersiella steg.','Studiedesign, urval, kontrollgrupp, biverkningar och tidigare känd information måste vägas in. Inte ett läkemedelsgodkännande.',trigger=not prior)
    if has(r'hovrättsdom|domstolsdom|court ruling|court judgment|litigation|rättstvist',title) and has(r'negativt|negatively|negative impact|förpliktar.{0,100}betala|ordered to pay',body):
        a=amount_near(body,r'avtalsvite|damages|penalty|skadestånd')
        rev=amount_ratio(a,profile,'totalRevenue','financialCurrency')
        facts=[title,'Bolaget beskriver negativ resultatpåverkan eller betalningsskyldighet.']
        if a: facts.append('Angivet belopp: '+fmt_amount(a)+'.')
        return set_result('Rättstvist – negativ resultateffekt','Negativ',60 if a else 52,facts,'Engångskostnad kan försämra periodens resultat.','Överklagande, avsättningar, kostnader och påverkan relativt normal vinst behöver verifieras.',dict(amount=a['amount'],currency=a['currency'],amount_label='Angivet belopp') if a else {},trigger=bool(a))
    # Narrow explicit order fallback: plural forms and actual received amounts.
    if unknown and has(r'\b(?:ordrar|order|orders|beställningar)\b',title) and has(r'erhållit|erhåller|received|receives|has secured|vunnit',body) and not has(r'avsiktsförklaring|non.binding|utan garanterad|no guaranteed|planerar|potential order',title):
        vals=monetary_values(title)
        if len(vals)==1:
            a=vals[0]; rev=amount_ratio(a,profile,'totalRevenue','financialCurrency')
            score=60 if rev is not None and rev>=5 else 55
            return set_result('Order','Positiv',score,[title,'Angivet ordervärde: '+fmt_amount(a)+'.'],'Ny orderingång, men belopp är inte vinst.','Leveransperiod, marginal och villkor behöver kontrolleras.',dict(amount=a['amount'],currency=a['currency'],amount_label='Ordervärde'))
    # Specific administrative/long-horizon events are classified without creating trades.
    if unknown and has(r'sista dag för handel|last day of trading|omvandling av BTA|conversion of BTA|teckningsoptioner|subscription warrants',title):
        return set_result('Administrativ värdepappershändelse','Neutral',20,[title],'Administrativt steg i tidigare finansiering; ingen ny resultatprognos.','Utspädning och likviditet kan påverka handeln.',trigger=False)
    if unknown and has(r'markanvisning|land allocation',title):
        return set_result('Markanvisning','Positiv',45,[title],'Möjligt framtida byggprojekt, inte kontrakterad försäljning.','Detaljplan, finansiering och tid till färdigställande är osäkra.',trigger=False)
    if unknown and has(r'utdelningsmål|utdelningspolicy|dividend policy|dividend target',title):
        return set_result('Utdelningspolicy','Positiv',45,[title],'Ny kapitalallokeringspolicy, inte ett beslutat utdelningsbelopp.','Framtida utdelning beror på resultat och kapitalstruktur.',trigger=False)
    if unknown and has(r'hållbarhetsbetyg|sustainability rating|firar tio år|celebrates ten years|presentation and Q&A|presentation och frågestund',title):
        return set_result('Informationsbesked','Neutral',20,[title],'Ingen tydlig ny ekonomisk effekt i beskedet.','Kontrollera om andra materiella uppgifter finns.',trigger=False)
    if unknown:
        # Never turn the absence of understanding into a false low score.
        item['review_v47']='Reservanalys: ingen entydig händelse eller ekonomisk riktning verifierad'
    return item
