"""Evidence-based secondary classification, independent of subsequent prices."""
import re
import math

def match(p,s): return re.search(p,s,re.I)
def num(s): return float(s.replace(',','.'))
def classify(i):
    title=str(i.get('title') or '').casefold()
    body=str(i.get('article_text') or '')
    if i.get('article_status')!='ok' or len(body)<180 or i.get('publication_precision')!='exact':
        return None
    b=re.split(r'För ytterligare information|For further information|Om bolaget|About the company|Kontakter',body,maxsplit=1,flags=re.I)[0][:6500]
    if match(r'extern analys|interview|intervju|research update|analyst comment',title):
        return None
    def result(kind,side,score,evidence,impact,risk):
        return kind,side,score,evidence,impact,risk
    if match(r'finansiella mål|financial targets|financial guidance|resultatprognos',title):
        m=match(r'(?:discontinue|withdraw|avskaffa|slopa|upphöra med|inte längre ha|inte längre tillämpa|tar bort|frångå|återkalla).{0,180}(?:target|mål|prognos|guidance)',b)
        if m and match(r'EBIT|rörelseresultat|operating profit',b):
            return result('Slopat resultatmål','Negativ',78,m.group(),'Tidigare resultatambition tas bort; tidpunkten för lönsamhet blir osäkrare.','Ett mål är inte en garanti eller en faktisk resultatförlust.')
    if match(r'finansiell uppdatering|financial update|trading update|rättar tidigare|corrects previously',title):
        m=match(r'(?:EBITDA|EBIT|rörelseresultat).{0,100}?(?:mellan|between)\s+(\d+(?:[.,]\d+)?)\s*(?:och|and|–|-)\s*(\d+(?:[.,]\d+)?)\s*(?:MSEK|Mkr|million SEK)\s*\((\d+(?:[.,]\d+)?)\)',b)
        if m and num(m[3])>0 and max(num(m[1]),num(m[2]))/num(m[3])<=.75:
            return result('Negativ resultatuppdatering','Negativ',82,m.group(),'Även övre delen av resultatintervallet är minst 25 % under jämförelseperioden.','Preliminärt utfall; marknadens förväntningar är okända.')
    if match(r'särläkemedelsstatus|orphan drug designation',title):
        m=match(r'(?:beviljat|beviljats|granted|has received|erhållit).{0,120}(?:särläkemedelsstatus|orphan drug designation)',b)
        if m and not match(r'ansöker|applies for|application submitted|avslag|denied',title):
            return result('Regulatorisk milstolpe','Positiv',65,m.group(),'Beviljad särläkemedelsstatus kan ge regulatoriska förmåner och villkorad exklusivitet.','Inte marknadsgodkännande; tidigare positiva besked kan vara inprisade.')
    if match(r'nettoomsättning|net sales|monthly revenue',title) and match(r'november|januari|februari|mars|april|maj|juni|juli|augusti|september|oktober|december|january|february|march|may|june|july|august|october',title):
        m=match(r'(?:ökning med|increase of|increased by)\s*(\d+(?:[.,]\d+)?)\s*(?:procent|percent|%)\s*(?:jämfört med|compared (?:with|to))\s*[^.;]{0,65}(?:föregående år|previous year|last year)',b)
        # A coordinated comparison may report MoM first and YoY second.
        coordinated=match(r'(?:ökning|increase).{0,95}?(?:och med|and by|and of)\s*(\d+(?:[.,]\d+)?)\s*(?:procent|percent|%)\s*(?:jämfört med|compared (?:with|to))\s*(?:[a-zåäö]+\s+)?(?:föregående år|previous year|last year)',b)
        if coordinated: m=coordinated
        if m and num(m[1])>=25:
            return result('Månadsomsättning','Positiv',72 if num(m[1])>=50 else 63,m.group(),'Kraftig rapporterad omsättningstillväxt mot föregående år.','Omsättning är inte vinst; jämförelsebas och förväntningar behöver kontrolleras.')
        m=match(r'(?:minskning om|minskning med|decrease of|decline of)\s*(\d+(?:[.,]\d+)?)\s*(?:procent|percent|%)\s*(?:jämfört med|compared (?:with|to))\s*[^.;]{0,65}(?:föregående år|previous year|last year)',b)
        adjusted=match(r'(?:arbetsdag|working day).{0,100}?(?:minskning|decrease|decline)(?: med| of| by)?\s*(\d+(?:[.,]\d+)?)\s*(?:procent|percent|%)',b)
        if not m and adjusted: m=adjusted
        if m and num(m[1])>=5:
            return result('Månadsomsättning','Negativ',60 if num(m[1])<15 else 72,m.group(),'Rapporterad omsättningsnedgång i jämförelseperioden.','Engångseffekter och arbetsdagar kan påverka jämförelsen.')
    if match(r'produktionsflytt|production relocation|kostnadsbesparing|cost savings',title):
        m=match(r'(?:annual net savings of|årlig(?:a)? nettobesparing(?:ar)? (?:på|om))\s*(?:at least|minst)?\s*(?:SEK\s*)?(\d+(?:[.,]\d+)?)\s*(?:million|miljoner kronor|MSEK|Mkr)',b)
        p=i.get('company_profile') or {}
        cap=p.get('marketCap')
        if m and isinstance(cap,(float,int)) and math.isfinite(cap) and cap>0 and p.get('currency')=='SEK':
            ratio=num(m[1])*1e6/cap*100
            if ratio>=1:
                return result('Kostnadsbesparing','Positiv',65 if ratio>=3 else 60,m.group(),f'Årlig nettobesparing motsvarar {ratio:.1f} % av börsvärdet; inte en värderingsprognos.','Tidigare aviserad flytt kan vara inprisad; besparing är ett estimat.')
    if match(r'positiva slutresultat|positive final results|positive topline results|positiva topline',title):
        m=match(r'(?:median overall survival|medianöverlevnad|median total överlevnad|median totalöverlevnad|median progressionsfri överlevnad|median progression.free survival).{0,100}?\d+\s*(?:days|dagar|months|månader)',b)
        if m and not match(r'failed to meet|uppnådde inte|misslyckades',b):
            prior=match(r'previously reported|tidigare rapporterade|tidigare kommunicerade',b)
            return result('Kliniska studieresultat','Positiv',60 if prior else 65,m.group(),'Positiva kliniska data stödjer fortsatt utveckling.','Tidigare resultat kan vara kända; studiedesign och regulatorisk risk kvarstår.')
    if match(r'hovrättsdom|court ruling|court judgment|rättstvist',title):
        m=match(r'(?:betala avtalsvite|pay damages|pay contractual penalties).{0,100}?(\d+(?:[.,]\d+)?)\s*(?:Mkr|MSEK|million SEK)',b)
        if m and match(r'negativt|negative impact|adversely',b):
            return result('Negativ rättstvist','Negativ',65,m.group(),'Dom med uttrycklig negativ resultatpåverkan.','Överklagande och slutliga kostnader kan ändra utfallet.')
    return None

def apply_v47(items):
    for i in items:
        old=i.get('news_score')
        if i.get('v47') or (old is not None and (not isinstance(old,(int,float)) or old>=70 or i.get('direction')=='Negativ')):
            continue
        r=classify(i)
        if not r:
            if old is None:
                i['v47_review']='Ej klassificerad efter reservanalys – manuell granskning'
            continue
        kind,side,score,evidence,impact,risk=r
        if old is not None and (score<=old or i.get('direction') not in (side,'Oklar','Osäker')):
            continue
        i.update(v47=dict(previous_score=old,rule=kind),analysis_version='4.7',news_type=kind,
                 direction=side,news_score=score,confidence='Medel',
                 analysis_signal=('VAKTA' if side=='Positiv' else 'BEAR – VAKTA') if score>=70 else 'AVVAKTA',
                 importance='Hög' if score>=70 else 'Medel',economic_case=impact,risk=risk,
                 decision_facts=[evidence],decision_evidence=[evidence],decision_missing=[],
                 decision_metrics={},decision_novelty='Nyhetsinnehåll bedömt; marknadsförväntningar ej verifierade',
                 potential_label='Riktad bevakning' if score>=70 else 'Följ kursreaktion',
                 score_components={'Reservanalys 4.7':score},v43_news_only_score=score,
                 catalyst_bonus=0,catalyst_components={})
