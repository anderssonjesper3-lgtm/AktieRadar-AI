"""Calendar derived only from public releases. No trade signals or order entry."""
import re,hashlib
from datetime import datetime,timedelta,date
from urllib.request import build_opener,Request,HTTPRedirectHandler
from urllib.parse import urljoin,urlsplit
from concurrent.futures import ThreadPoolExecutor
from future_v71 import extract,SCENARIOS,CUES,TZ,stamp
from monitor_v69 import ROOT,read,save,MIN,end,regular

FILE='calendar71.json'
COURT='https://www.domstol.se/goteborgs-tingsratt/om-sveriges-domstolar/for-dig-som-journalist/nyheter-och-pressmeddelanden/'
EMA='https://www.ema.europa.eu/en/news.xml'
FDA='https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml'
ACTIVE=('Planerad','Inväntar besked')
REVISION=r'flyttar|flyttas|ändrat datum|nytt datum|tidigarelägg|senarelägg|skjuter upp|skjuts upp|inställd|ställs in|ställer in|cancel[ls]|reschedul|postpon|new date|change of date|revised date'
OUTCOMES={
 'Domstol':r'avslår|avslag|avslagit|beviljar|beviljat|upphör|upphäver|meddelat dom|court (?:denies|grants|rules)|rekonstruktion.{0,30}förlängs',
 'Bolagsstämma':r'kommuniké|beslut vid|resolutions? (?:at|from)|bulletin from|report from',
 'Läkemedelsbesked':r'godkänt|godkänner|avslag|positivt yttrande|negative opinion|positive opinion|approves|approval received|grants approval|rejects',
 'Granskningsstart':r'inlett granskning|review has started|starts review|review commenced',
 'Finansiering':r'emissionsutfall|utfall.{0,38}emission|outcome.{0,45}issue|säkrat finansiering|financing secured',
 'Rapport':r'bokslutskommuniké|delårsrapport|year.end report|interim report|quarterly report|report for the (first|second|third|fourth)',
 'Studieresultat':r'presenterar|redovisar|visar|announces|reports|demonstrates',
 'Upphandling':r'tilldelats|vinner|awarded|vunnit|tilldelningsbeslut',
 'Myndighetsbeslut':r'beviljat|beslutat|godkänner|avslår|approved|rejected',
 'Kapitalmarknadsdag':r'presenterar|presents|kommunicerar|uppdaterar'}
def key(c):
    return '|'.join((c['company'],c['kind'],c['start'],c['end']))

def instant(c):
    return datetime.fromisoformat(c['start']+'T'+(c['time'] or '00:00')).replace(tzinfo=TZ)

def authority(c):
    t=c['evidence']+' '+c['title']
    if c['kind']=='Domstol' and re.search('göteborg|gothenburg',t,re.I):return COURT
    if c['kind'] in ('Granskningsstart','Läkemedelsbesked'):
        if re.search(r'\b(EMA|CHMP)\b',t,re.I):return EMA
        if re.search(r'\bFDA\b',t,re.I):return FDA

def rank(c):
    return (bool(c['time']),c['certainty']=='Angivet datum',bool(re.search('å|ä|ö',c['evidence'],re.I)),c['published'])

def ingest(book,items,now):
    rows=book['events'];seen=book['seen']
    for i in sorted(items,key=lambda x:stamp(x.get('published')) or now):
        pub=stamp(i.get('published'))
        if not pub or pub>now or not i.get('company'):continue
        fingerprint=hashlib.sha256(str((i['company'],i['title'],i.get('url'),i['published'],i.get('article_text') or i.get('description'))).encode()).hexdigest()[:24]
        if fingerprint in seen:continue
        fresh=list(extract(i))
        title=i['title'];changed=re.search(REVISION,title,re.I)
        for old in list(rows.values()):
            if old['company']!=i['company'] or old['status'] not in ACTIVE or pub<=stamp(old['published']):continue
            kind=old['kind'];diff=(pub.date()-date.fromisoformat(old['start'])).days
            related=dict(CUES)[kind].search(title) or any(x['kind']==kind for x in fresh)
            if kind=='Domstol' and re.search('rekonstruktion|bankruptcy|konkurs',title,re.I):related=True
            if changed and related and (not fresh or len({x['start'] for x in fresh if x['kind']==kind})==1):
                match=[r for r in rows.values() if r['company']==i['company'] and r['kind']==kind and r['status'] in ACTIVE]
                if len(match)==1 or old['start'] in (i.get('article_text') or ''):
                    old.update(status='Ändrad eller inställd',follow=i.get('url'),follow_title=title,changed=pub.isoformat())
            elif -2<=diff and str(pub.date()-timedelta(days=7))<=old['end'] and re.search(OUTCOMES[kind],title,re.I) and (
                  related or kind in ('Domstol','Upphandling','Finansiering')) and not re.search(r'inbjudan|invitation|kommer att|will publish|planerar|expected|notice of|kallelse|prelimin|timetable',title,re.I):
                old.update(status='Möjligt utfall publicerat',follow=i.get('url'),follow_title=title,changed=pub.isoformat())
        for c in fresh:
            if c['end']<str(now.date()):continue
            k=key(c);old=rows.get(k)
            if old:
                if old['status'] not in ACTIVE and not changed:continue
                if not changed and c['time'] and old['time'] and c['time']!=old['time']:
                    old['conflict']=True
                    old['alternative']=c['time']
                    continue
                if not changed and (old.get('conflict') or rank(c)<=rank(old)):continue
                c.update(alerts=old['alerts'],prices=old['prices'])
            if changed and re.search('inställd|ställs in|ställer in|cancel[ls]',title,re.I):continue
            if c['certainty']!='Period':
                for r in rows.values():
                    if r['company']==c['company'] and r['kind']==c['kind'] and r['certainty']=='Period' and r['start']<=c['start']<=r['end'] and r['status'] in ACTIVE:
                        r.update(status='Datum preciserat',follow=c['url'],follow_title=c['title'])
            c['added']=now.isoformat()
            rows[k]=c
        seen[fingerprint]=str(now.date())
    book['seen']={k:v for k,v in seen.items() if v>=str(now.date()-timedelta(days=21))}
    for c in rows.values():
        if c['status'] not in ACTIVE:continue
        if c['end']<str(now.date()-timedelta(days=7)):c['status']='Utfall saknas'
        elif c['end']<str(now.date()) or (c['time'] and instant(c)<=now):c['status']='Inväntar besked'

def allowed(url):
    try:
        p=urlsplit(url)
        return p.scheme=='https' and p.netloc in ('news.cision.com','mfn.se','www.mfn.se','view.news.eu.nasdaq.com','investors.mildef.com','www.ovzon.com')
    except ValueError:return False

def due(c,now):
    if c['status']!='Planerad' or c['certainty']!='Angivet datum' or not allowed(c['url']):return
    gap=instant(c)-now
    if gap<=timedelta(0) or c.get('conflict') or c.get('changed_source'):return
    if c.get('agency',{}).get('hits'):return
    if c['time'] and 0<gap/MIN<=30 and (not c['alerts'] or c['impact']>=75):return 'Snart'
    if gap<=timedelta(days=1) and not c['alerts'] and 8<=now.hour<20:
        if c['time'] and gap<90*MIN:return
        return 'Förhandsbesked'

def message(c,stage):
    score,up,down=SCENARIOS[c['kind']]
    return '\n'.join(['📅 FRAMTIDSRADAR 7.1 · '+('inom 30 min' if stage=='Snart' else 'inför händelse'),
          c['company']+' · '+c['kind'],c['start']+' · '+(c['time']+' svensk tid' if c['time'] else 'tid saknas'),
          'Bevakningsprioritet '+str(score)+'/100','Positivt scenario · '+up,'Negativt scenario · '+down,
          'Utfallet är okänt. Kalenderpåminnelse, ingen handelssignal.',c['url']])

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def source(url):
    from bs4 import BeautifulSoup
    if url not in (COURT,EMA,FDA):raise ValueError('unsupported source')
    with build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'AktieRadar/7.1'}),timeout=7) as r:
        raw=r.read(2000000)
    if url==COURT:
        soup=BeautifulSoup(raw,'html.parser')
        links=[(' '.join(a.stripped_strings),urljoin(url,a['href'])) for a in soup.select('a[href*="/nyheter/"]')]
    else:
        from xml.etree import ElementTree
        links=[(i.findtext('title') or '',i.findtext('link') or '') for i in ElementTree.fromstring(raw).iter('item')]
    links=[(t,u) for t,u in links if t and urlsplit(u).scheme=='https' and urlsplit(u).hostname==urlsplit(url).hostname]
    if not links:raise ValueError('no entries')
    return links

def prices(ticker):
    from archive_v67 import download
    return download(ticker)

def refresh(c,now,fetch,quotes,tickers):
    from article_context import read_article
    url=authority(c)
    if url:
        try:
            hits=[(t,u) for t,u in fetch(url) if re.search(r'(?<!\w)'+re.escape(c['company'])+r'(?!\w)',t,re.I)]
            c['agency']=dict(url=url,at=now.isoformat(),ok=True,hits=hits[:3])
        except Exception:c['agency']=dict(url=url,at=now.isoformat(),ok=False,hits=[])
    if allowed(c['url']) and (not c.get('checked') or now-stamp(c['checked'])>=60*MIN):
        article=read_article(c['url'])
        c['checked']=now.isoformat()
        c['readable']=article.get('status')=='ok'
        if c['readable']:
            newer=list(extract(dict(c,article_text=article['text'])))
            same=[x for x in newer if x['kind']==c['kind']]
            c['changed_source']=bool(same and not any(key(x)==key(c) and (not c['time'] or c['time']==x['time']) for x in same))
    ticker=tickers.get(c['company'],'').replace(' ','-')
    if not re.fullmatch('[a-zA-Z0-9-]+',ticker) or not regular(now) or not 9<=now.hour<19:return
    try:
        bars=quotes(ticker+'.ST')
        limit=min(now,instant(c))
        seq=[b for b in bars if b['t']+MIN<=limit and b['volume']>0 and b['t']<end(b['t']) and b['t'].hour>=9]
        if seq:
            last=seq[-1]
            point=[(last['t']+MIN).isoformat(),last['close']]
            if not c['prices'] or point[0]>c['prices'][-1][0]:c['prices'].append(point)
    except Exception:c['quote_error']=now.isoformat()

def merge(local,remote):
    out=dict(events=dict(remote.get('events',{})),seen={**remote.get('seen',{}),**local['seen']})
    for k,c in local['events'].items():
        old=out['events'].get(k)
        if old:
            latest=max((c,old),key=lambda x:(x['status'] not in ACTIVE,x.get('changed',x['published']),x.get('checked','')))
            c=dict(latest,alerts={**c['alerts'],**old['alerts']},prices=sorted(dict(old['prices']+c['prices']).items()))
        out['events'][k]=c
    return out

def run(state,config,notify,now=None,directory=ROOT,fetch=source,quotes=prices):
    now=stamp(now or datetime.now(TZ));path=directory/FILE
    book=read(path) or dict(events={},seen={})
    ingest(book,[e['item'] for e in state.values() if e.get('item')],now)
    pending=[c for c in book['events'].values() if c['status'] in ACTIVE and c.get('assessed')!=str(now.date())]
    if pending:
        stats=scenario_ranges(directory,now)
        for c in pending:
            c['ranges']=stats.get(c['kind'])
            c['assessed']=str(now.date())
    active=[c for c in book['events'].values() if c['status'] in ACTIVE]
    near=[c for c in active if -1<=(instant(c).date()-now.date()).days<=4 and c['certainty']!='Period']
    tickers={x['name']:x.get('ticker') or '' for x in config['companies']}
    status=dict(active=len(active),near=len(near),sent=0,failed=0)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs=[pool.submit(refresh,c,now,fetch,quotes,tickers) for c in near]
        for j in jobs:
            try:j.result()
            except Exception:status['failed']+=1
    status.update(source_ok=sum(c.get('agency',{}).get('ok',False) for c in near),
                  source_failed=sum('agency' in c and not c['agency']['ok'] for c in near))
    save(path,book)
    for c in sorted(near,key=lambda x:-x['impact']):
        stage=due(c,now)
        if not stage or stage in c['alerts']:continue
        try:notify(message(c,stage))
        except Exception:status['failed']+=1;continue
        c['alerts'][stage]=now.isoformat()
        save(path,book);status['sent']+=1
    return status

def scenario_ranges(directory,now):
    """Separate actual event outcomes from ordinary volatility. One observation per issuer/day."""
    from statistics import median
    from collections import defaultdict
    groups=defaultdict(dict)
    for path in sorted(directory.glob('shadow68_????-??.json'))[-13:]:
        for x in read(path).values():
            out=x.get('out');ref=x.get('ref')
            if not out or not ref or not stamp(out.get('last')) or stamp(out['last'])>=now:continue
            title=x['title']
            if re.search('kallelse|inbjudan|invitation|timetable|expected|will publish|kalender|prelimin|inför ',title,re.I):continue
            for kind,rule in OUTCOMES.items():
                if not re.search(rule,title,re.I):continue
                if kind not in ('Finansiering','Rapport','Upphandling') and not dict(CUES)[kind].search(title):continue
                groups[kind][(x['company'],str(stamp(out['last']).date()))]=100*(out['close']/ref-1)
    result={}
    for kind,rows in groups.items():
        stats={}
        for sign,label in [(1,'up'),(-1,'down')]:
            values=[v for v in rows.values() if v*sign>0]
            if len(values)>=8 and len({k[0] for k,v in rows.items() if sign*v>0})>=4:
                stats[label]=[round(median(values),2),len(values)]
        if len(stats)==2:result[kind]=stats
    return result
