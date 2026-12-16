"""Bounded public MFN archive import, separate from alerts.
No guessed issuer slugs, no paywall bypass, no fabricated detection/quotes."""
import hashlib, re, time
from datetime import timedelta
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from news_scanner import extract_mfn_html
from article_context import read_article
from analysis_v4 import assess_v42
from news_ai_pilot import assess_impact, detailed_assessment, deduplicate_news, _swedish
from market_context import archive_events, stamp

PRIORITY=('Acconeer','Clavister','PowerCell','W5 Solutions','White Pearl Technology','Saxlund','Fractal Gaming','Tobii','FSport','Arctic Blue Beverages')
# Explicit operational caps per daily history run. No automatic rapid retry.
MAX_PAGES=12
MAX_ARTICLES=48

def known_issuers(events):
    result={}
    ambiguous=set()
    for e in events:
        u=urlparse(e.get('url') or '')
        parts=u.path.strip('/').split('/')
        if u.scheme!='https' or u.hostname not in ('mfn.se','www.mfn.se') or len(parts)!=3 or parts[0]!='a' or not re.fullmatch(r'[a-z0-9-]+',parts[1]):continue
        slug=parts[1];company=e.get('company')
        if not company:continue
        if slug in result and result[slug]!=company:ambiguous.add(slug)
        else:result[slug]=company
    return {s:c for s,c in result.items() if s not in ambiguous}

def fetch_page(slug):
    url='https://mfn.se/all/a/'+slug
    req=Request(url,headers={'User-Agent':'AktieRadar historical research/1.0'})
    with urlopen(req,timeout=12) as res:
        if urlparse(res.geturl()).hostname not in ('mfn.se','www.mfn.se'):return []
        raw=res.read(2_000_000).decode('utf-8',errors='replace')
    return extract_mfn_html(raw,url)

def backfill(events,now,progress=None,fetch=fetch_page,article_fetch=read_article,lookback_days=90):
    progress=dict(progress or {})
    issuers=known_issuers(events)
    urls={e.get('url','').replace('://www.','://').removesuffix('.iframe') for e in events}
    # Prioritize the first pass on the studied cases, then rotate oldest attempts.
    slugs=sorted(issuers,key=lambda s:(bool(progress.get(s)),0 if issuers[s] in PRIORITY else 1,progress.get(s,{}).get('attempted',''),s))
    entries={}; attempted=0; imported=0; pages=0
    for slug in slugs[:MAX_PAGES]:
        if attempted>=MAX_ARTICLES:break
        company=issuers[slug]
        record={'attempted':now.isoformat(),'status':'unknown','imported':0}
        progress[slug]=record
        try:
            rows=fetch(slug)
            pages+=1
        except Exception as exc:
            record['status']=type(exc).__name__;continue
        candidates=[]
        for r in rows:
            pub=stamp(r.get('date'))
            url=r.get('link','')
            u=urlparse(url);parts=u.path.strip('/').split('/')
            if not pub or r.get('publication_precision')!='exact' or not timedelta(0)<now-pub<=timedelta(days=lookback_days):continue
            if u.hostname not in ('mfn.se','www.mfn.se') or len(parts)!=3 or parts[:2]!=['a',slug]:continue
            if url.replace('://www.','://').removesuffix('.iframe') in urls:continue
            key='HISTORY:'+hashlib.sha256(url.encode()).hexdigest()[:24]
            candidates.append(dict(id=key,company=company,title=r['title'],url=url,published=pub.isoformat(),publication_precision='exact',source='MFN',description=''))
        candidates=deduplicate_news(candidates)
        record['listed_candidates']=len(candidates)
        record['status']='parsed' if rows else 'empty_or_unparsed'
        # Oldest first, at most eight articles from a single issuer per run.
        for item in sorted(candidates,key=lambda x:x['published'])[:8]:
            if attempted>=MAX_ARTICLES:break
            attempted+=1
            try:
                article=article_fetch(item['url'])
                body=article.get('text','')
                if article.get('status')!='ok' or len(body)<=len(item['title'])+35:continue
                # Independently corroborate the exact listing time in the article
                # header. Prevent a timestamp from an adjacent listing row.
                from historical_replay import exact_publication
                check=dict(item,publication_precision='unknown')
                exact=exact_publication(check,body)
                if exact!=stamp(item['published']):continue
                item.update(article_text=body,article_status='ok')
                item.update(assess_impact(dict(item,description=body)))
                # No present-day fundamentals inserted into historical analysis.
                item.update(assess_v42(item,article,{},detailed_assessment(item,article,{})))
                entries[item['id']]=dict(item=item,first_seen=now.isoformat(),observations={},
                                         archive_origin='MFN historical retrieval',history_only=True)
                imported+=1;record['imported']+=1
            except Exception as exc:
                print('Historical article unavailable:',type(exc).__name__,flush=True)
            finally:
                if article_fetch is read_article:time.sleep(.35)
        if fetch is fetch_page:time.sleep(.5)
    merged=archive_events(entries,events)
    return merged,progress,dict(known_issuers=len(issuers),pages=pages,attempted_articles=attempted,imported=imported)
