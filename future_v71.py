"""Extract dated public catalysts. A window is never converted to an exact appointment."""
import re,calendar
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from reaction_v57 import stamp
from urllib.parse import urlsplit
TZ=ZoneInfo('Europe/Stockholm')
MONTH={v:i for names in ('januari februari mars april maj juni juli augusti september oktober november december','january february march april may june july august september october november december') for i,v in enumerate(names.split(),1)}
MONTH.update({k[:3]:v for k,v in list(MONTH.items())})
M='(?:'+'|'.join(MONTH)+')'
DATE=re.compile(r'(?<![\d-])(?:20\d\d-\d\d-\d\d|\d{1,2}(?:st|nd|rd|th)?\s+'+M+r'\.?\s+20\d\d|'+M+r'\.?\s+\d{1,2},?\s+20\d\d|(?:Q[1-4]|H[12]|(?:första|andra|tredje|fjärde|first|second|third|fourth) (?:kvartalet|halvåret|quarter|half)(?: of)?)\s+20\d\d|'+M+r'\s+20\d\d)\b',re.I)
TIME=re.compile(r'(?:(?:kl\.?|klockan|at|time|,|på)\s*)?(\d{1,2})[:.](\d\d)(?::\d\d)?(?:\s*(am|pm|a\.m\.|p\.m\.))?\b',re.I)
# category, cue, materiality, upside driver, downside driver
RULES=[
 ('Domstol',r'tingsrätt\w*|kammarrätt\w*|hovrätt\w*|domstol\w*|court\b|plansammanträde|domslut',95,'Gynnsamt beslut eller fortsatt rekonstruktion','Avslag eller avbruten rekonstruktion'),
 ('Granskningsstart',r'begin the review|start of (?:the )?review|scheduled to (?:begin|start)|påbörja granskningen|planeras inledas|granskningen inleds|inleda granskningen',45,'Prövningen inleds enligt plan','Försenad granskning'),
 ('Läkemedelsbesked',r'\b(?:fda|ema|chmp|pdufa)\b|marknadsgodkännande|marketing authori[sz]ation',93,'Godkännande med bred indikation','Avslag, begränsning eller krav på mer data'),
 ('Studieresultat',r'studieresultat|top[ -]?line(?: data| results)?|read[ -]?out|(?:resultat|data|results).{0,32}(?:studie|prövning|trial|phase|fas [123i])|(?:trial|studie\w*|phase [123i]+).{0,32}(?:data|results|resultat)',88,'Primärt effektmått uppnås med god säkerhet','Missat effektmått eller säkerhetsproblem'),
 ('Upphandling',r'tilldelningsbeslut|upphandlingsbeslut|tender (?:award|decision)|procurement decision|contract award decision',77,'Tilldelning med gynnsamt ordervärde','Förlorad tilldelning eller överprövning'),
 ('Myndighetsbeslut',r'myndighetsbeslut|myndighetsgodkännande|tillståndsbeslut|regulatory (?:approval|decision)|konkurrensverket|finansinspektionens beslut',82,'Tillstånd utan betungande villkor','Förbud eller försenat godkännande'),
 ('Finansiering',r'finansieringsbeslut|financing decision|(?:utfall|outcome|result).{0,40}(?:emission|rights issue)|(?:emission|rights issue).{0,38}(?:utfall|outcome)|kreditbeslut|refinansieringsbeslut',78,'Säkrad finansiering med goda villkor','Finansieringsgap eller stor utspädning'),
 ('Rapport',r'bokslutskommuniké|delårsrapport|kvartalsrapport|årsredovisning|year.end report|interim report|quarterly report|report for the (?:first|second|third|fourth)|annual report|(?:q[1-4]|quarter) (?:report|results)|rapport för (?:det )?\w+ kvartalet',68,'Resultat eller prognos över förväntan','Svag marginal eller sänkt prognos'),
 ('Bolagsstämma',r'(?:års|bolags)stämma\w*|general meeting|\bagm\b|\begm\b',42,'Marknaden välkomnar beslutet','Förslag avslås eller villkor försämras'),
 ('Kapitalmarknadsdag',r'kapitalmarknadsdag\w*|capital markets day',51,'Höjda finansiella mål','Sänkta mål eller oväntade investeringar')]
SCENARIOS={k:(score,up,down) for k,_,score,up,down in RULES}
CUES=[(k,re.compile(p,re.I)) for k,p,*_ in RULES]
def dates(raw):
    t=raw.lower().replace(',','').replace('.','')
    if '-' in t:
        d=date.fromisoformat(t);return d,d
    year=int(t[-4:]);words=t[:-4].strip().split()
    if words[0] in MONTH or words[-1] in MONTH:
        month=MONTH.get(words[0],MONTH.get(words[-1]))
        if len(words)>1:
            d=date(year,month,int(re.search(r'\d+',t).group()));return d,d
        last=month
    else:
        width=6 if 'hal' in t or t.startswith('h') else 3
        n=int(t[1]) if t[0] in 'qh' else 1+next(i for i,s in enumerate(('första first','andra second','tredje third','fjärde fourth')) if words[0] in s.split())
        month=1+(n-1)*width; last=month+width-1
    return date(year,month,1),date(year,last,calendar.monthrange(year,last)[1])

def dates_safe(raw):
    try:
        a,b=dates(raw)
        return a==b
    except (ValueError,IndexError,StopIteration):return True

def extract(i):
    pub=stamp(i.get('published'))
    if not pub or not i.get('company'):return
    text=' '.join((i.get('article_text') or i.get('description') or '').split())[:100000]
    if i['title'].casefold() not in text.casefold():text=i['title']+'. '+text
    year=re.search(r'finansiella rapporter (?:under )?(20\d\d)',text[:230],re.I)
    if year:
        text=re.sub(r'\b(\d{1,2} '+M+r')(?=[:.])',lambda x:x[1]+' '+year[1],text,flags=re.I)
    for m in DATE.finditer(text):
        try:a,b=dates(m.group())
        except (ValueError,IndexError,StopIteration):continue
        if b<pub.date() or (a-pub.date()).days>730:continue
        left=re.split(r'[!?;•]|(?<!kl)\.\s+(?=[A-ZÅÄÖ])',text[max(0,m.start()-155):m.start()])[-1]
        right=re.split(r'[!?;•]|\.\s+(?=[A-ZÅÄÖ])',text[m.end():m.end()+112])[0]
        if re.search(r'[–-]\s*$',left) and re.search(r'\d\s*(?:'+M+r')?\s*(?:20\d\d)?\s*[–-]\s*$',left,re.I):continue
        if re.match(r'\s*[–-]\s*\d',right):continue
        prev=[x for x in DATE.finditer(left) if dates_safe(x.group())]
        if prev:left=left[prev[-1].end():]
        if DATE.search(right):right=right[:DATE.search(right).start()]
        phrase=(left+m.group()+right).strip()
        if re.search(r'anmäl|register|record date|avstämningsdag|fullmakt|aktiebok|attendance|notification|senast inkom|rätt att delta|proxies|participate|voting rights|sista dag för|perioden avsluta|financial year ending',left[-95:],re.I):continue
        if re.search(r'tidigare (?:planerad|kommunicerad)|previously (?:scheduled|announced)|flyttas från|postponed from|uppskjuten från',left[-55:],re.I):continue
        candidates=[]
        for kind,rule in CUES:
            matches=list(rule.finditer(left))
            if matches:candidates.append((len(left)-matches[-1].end(),kind))
            f=rule.search(right)
            if f and re.match(r'\s*[:–-]?\s*(?:offentliggörande av |announcement of (?:the )?(?:final )?)?$',right[:f.start()],re.I):
                candidates.append((-1,kind))
            elif f and (not left.strip(' :–-') or len(left.strip())<12 or re.match(r'\s*(?:ska|kommer|will|väntas|[-–:])',right,re.I)):candidates.append((f.start()+5,kind))
        if not candidates:continue
        dist,kind=min(candidates)
        if dist>95:continue
        if kind=='Granskningsstart' and not re.search(r'CHMP|EMA|FDA|review|granskning',phrase,re.I):continue
        if kind=='Läkemedelsbesked' and not re.search(r'besked|beslut|godkänn|opinion|PDUFA|decision|approval|action date',phrase,re.I):continue
        if a!=b and re.search(r'(?:för|for|for the) $',left,re.I):continue
        if kind=='Bolagsstämma' and re.search(r'godkänner förslaget|minutes of|protokoll|slutför|available for review|om inte styrelsen|betalning|teckningstid',phrase,re.I):continue
        if kind=='Finansiering' and re.search(r'mätperiod|measurement period',right[:32],re.I):continue
        if kind=='Domstol' and not re.search('beslut|dom meddelas|domslut|förhandling|pröv|sammanträde|ruling|hearing|decision',phrase,re.I):continue
        if kind=='Bolagsstämma' and re.search(r'valberedning|förslag till|styrelsen föreslår|beslutade|beslut vid|pursuant|bemyndigande|nomination|inför årsstämman|held on .{0,30}resolved',left,re.I):continue
        if kind=='Rapport' and re.search('rapportperiod|rapporten för|fiscal|period ended|för perioden|as of|ending|publicerades|enligt|according to',left[-65:],re.I):continue
        if a!=b and not re.search('planer|vänt|beräkn|kommer|under |expect|planned|anticipat|scheduled|target|during| in | by |guidance|avser|bedöm|målsätt',phrase,re.I):continue
        if a==pub.date() and not re.search(r'kommer att|will |kallas|hålls|scheduled|meddelar beslut',phrase,re.I):continue
        hm=None
        clock=re.match(r'\s*(?:denna dag\s+)?'+TIME.pattern,right,re.I) or re.search(TIME.pattern+r'\s*(?:cet|cest)?\s*(?:on |den )?$',left,re.I)
        if a==b and clock and not re.search(r'\b(?:est|edt|et|pst|pt|gmt|utc)\b',phrase,re.I):
            h,mi,amp=clock.groups();h=int(h);mi=int(mi)
            if amp:h=h%12+12*amp.lower().startswith('p')
            if h<24 and mi<60:hm=f'{h:02}:{mi:02}'
        if a==pub.date() and (not hm or hm<=pub.strftime('%H:%M')):continue
        tentative=bool(re.search(r'prelimin|plans to|planeras|omkring|around|intended|conditional|provisional|förvänt|förutsatt|förhopp|beräkn|väntas|planerar|avser|expect|subject to|tentativ|anticipat|intends|targeting|estimated|aims|målsätt|villkorat|senast |\bby ',phrase,re.I))
        if kind=='Finansiering' and re.search(r'prelimin|subject to change',text[max(0,m.start()-650):m.start()],re.I):tentative=True
        yield dict(company=i['company'],kind=kind,start=str(a),end=str(b),time=hm,
                   certainty='Period' if a!=b else 'Preliminärt' if tentative else 'Angivet datum',
                   published=pub.isoformat(),url=i.get('url',''),title=i['title'],evidence=phrase,
                   impact=SCENARIOS[kind][0],status='Planerad',alerts={},prices=[])
