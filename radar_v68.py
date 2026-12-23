"""Read-only challenger. No quote lookup, order placement or outbound messaging."""
import re
from statistics import median
from urllib.parse import urlsplit
from day_v65 import MIN, regular, end
from day_v66 import predict
from reaction_v57 import stamp, anchor, num, family
from zone_v63 import symbol

# Headline, body corroboration, novelty prior. Neither bonus nor route uses subsequent quotes.
RULES = [
 ('Utlicensiering',r'utlicensier|out.licen[cs]|licensavtal|licen[cs]e agreement',r'up.front|upfront|royalt|förskott|milestone',98),
 ('Patentansökan',r'(?:ansök|appl\w*|fil\w*).{0,80}patent|patentansök|patent application',r'patent|skydd|protection',78),
 ('Beviljat patent',r'(?:granted|bevilja|erhåll).{0,45}patent|patent granted',r'patent',88),
 ('Låneförlängning',r'förläng\w*.{0,35}lån|extend\w*.{0,35}loan',r'förfall|maturity|villkor|terms',90),
 ('Finansiering',r'kreditgodkännande|credit approval|refinan[sc]|omfinansier',r'kredit|credit|financ|lån|loan',86),
 ('Studieresultat',r'studieresultat|clinical results|endpoint|studiedata|trial results',r'patient|effekt|endpoint|efficacy',92),
 ('Studiestart',r'första patient|first patient|first participants|fas [123i]|phase [123i]',r'dos|patient|study|studie',65),
 ('Regulatorisk ansökan',r'application.{0,55}marketing authori|ansökan.{0,45}marknadsgodkännande',r'application|ansökan',66),
 ('Marknadsgodkännande',r'marknadsgodkännande|marketing authori[sz]ation|fda approv',r'godkänn|approv|authori',95),
 ('Kundtillväxt',r'nya användare|new users|nya kunder|new subscribers',r'kund|user|customer|avtal|kontrakt',84),
 ('Avyttring',r'avyttr|divest|säljer fastighet|sale of (?:its|the)',r'köpeskilling|avtal|agreement|proceeds|purchase price',76),
 ('Statligt stöd',r'statligt stöd|government support|bevilja\w*.*bidrag|awarded.*grant',r'grant|stöd|government|bidrag',85),
 ('Produktionsstart',r'produktionsstart|start\w*.{0,25}production|kommersiell drift',r'production|produktion|drift',72),
 ('Kreditavtal',r'låneavtal|kreditfacilitet|credit facility|loan agreement',r'lån|loan|kredit|credit',63),
 ('Förlängt kundavtal',r'partnership extension|förläng\w*.{0,35}kundavtal',r'partner|contract|avtal',72),
 ('Entreprenad',r'bygger ny\w* .{1,50} för ',r'entreprenad|order|kontrakt|uppdrag',72),
 ('Kommersiellt avtal',r'installationsuppdrag|(?:signs?|teckn\w*|vinner|wins?|receives?|erhåll\w*|får|tilldelas|signed|secured).{0,105}(?:order|avtal|kontrakt|contract|agreement|uppdrag)',r'kund|order|contract|avtal|agreement|kund|customer|kontrakt',80),
]
NEG=r'\b(?:ej bevilja\w*|nekas|misslycka\w*|failed|fails|reject\w*|denied|withdraw\w*|förlorar|loses|terminat\w*|uppsägning|cancel\w*|not met|inte uppnå\w*|did not|negative results|negativa resultat)\b'
TENTATIVE=r'\b(?:avser|planerar|utreder|intends?|proposed|plans?|non.binding|avsiktsförklaring|letter of intent|möjlig|potential)\b'
WEIGHTS={'Överraskning':20,'Liknande reaktioner':20,'Ekonomisk betydelse':20,
         'Storlek och volatilitet':15,'Verifiering':15,'Bolagshistorik':10}
def clamp(v):
    return min(100,max(0,round(v)))

def evidence(i,f):
    title=' '.join((i.get('title') or '').lower().split())
    body=' '.join((i.get('article_text') or '').lower().split()).removeprefix(title)[:4000]
    host=(urlsplit(i.get('url') or '').hostname or '').lower()
    press=any(host==h or host.endswith('.'+h) for h in
              ('mfn.se','cision.com','globenewswire.com','nasdaq.com','bequoted.com','newsweb.oslobors.no'))
    external=f.get('news_type')=='Extern analys'
    ok=f.get('article_status')=='ok' and i.get('article_status')=='ok' and len(body)>=80
    match=next(((k,w) for k,h,b,w in RULES if re.search(h,title) and re.search(b,body)),None)
    kind,novelty=match or (f.get('news_type') or 'Okänd',50)
    verified=bool(ok and press and not external and i.get('segment_verified') and
                  (match or (f.get('direction')=='Positiv' and f.get('confidence') in ('Hög','Medel'))))
    negative=bool(re.search(NEG,title) or f.get('direction')=='Negativ')
    uncertain=bool(re.search(TENTATIVE,title))
    diagnostics=[]
    if not ok: diagnostics.append('Artikel saknas eller är för kort')
    if f.get('confidence')=='Låg':diagnostics.append('Låg säkerhet i grundanalysen')
    if not press or external:diagnostics.append('Ej verifierat bolagsmeddelande')
    if not i.get('segment_verified'):diagnostics.append('Segment ej verifierat')
    if negative:diagnostics.append('Negativt besked')
    if uncertain:diagnostics.append('Preliminärt besked')
    return dict(kind=kind,novelty=novelty,verified=verified,negative=negative,uncertain=uncertain,
                matched=bool(match),diagnostics=diagnostics)

def scenario(c,cases,at=None,price=None,path=()):
    a=stamp(c['start'])
    if not c['model_ok'] or not regular(a):return None
    t=dict(company=c['company'],kind=c['kind'],score=c['news'],segment=c['segment'],
           phase=c['phase'],anchor=a,pub=stamp(c['published']),size66=c['share'],direction='Positiv')
    base=c.get('ref')
    if at and (not base or not price or at<a or at>end(a)-15*MIN):return None
    m=predict(t,cases,at or a,100*(price/base-1) if at else None,path)
    if not m or m['n']<3:return None
    m['path']=[[u.isoformat(),vs] for u,vs in m['path']]
    if at:m.update(at=at.isoformat(),price=price)
    return m

def assess(group,now,cases):
    variants=[]
    for e in group:
        i=e['item'];f=e['evaluation_first']
        v=evidence(i,f)
        variants.append((v,i,f,e))
    v,i,f,e=max(variants,key=lambda x:(x[0]['verified'],x[0]['matched'],x[2].get('news_score') or 0))
    company=i['company']
    pub=stamp(i['published']);start=anchor(pub)
    risk=f.get('risk_v49') or {}
    ft=f.get('features_v50') or {}
    share=ft.get('amount_revenue')
    base=max([a.get('news_score') or 0 for _,_,a,_ in variants])
    negative=any(x['negative'] for x,_,_,_ in variants)
    tentative=any(x['uncertain'] for x,_,_,_ in variants)
    financing=any(re.search(r'emission|teckningsoption|share issue|rights issue|issuance of|utspädning|dilution|convertible',q['title'],re.I) for _,q,_,_ in variants)
    danger=any((a.get('risk_v49') or {}).get('level') not in ('Låg identifierad','Förhöjd')
               or (a.get('risk_v49') or {}).get('forecast_hold') or
               ((a.get('forecast_v59') or {}).get('first60') or {}).get('hold')
               or (a.get('reaction_v57') or {}).get('risk_reference') for _,_,a,_ in variants)
    caution=v['kind'] in ('Regulatorisk ansökan','Kreditavtal','Patentansökan','Finansiering','Låneförlängning','Studiestart')
    blocked=bool(danger or negative or tentative or financing or caution or not v['verified']
                 or f.get('direction')!='Positiv')
    if v['kind']=='Kommersiellt avtal' and re.search(r'om ny e-handelsplattform|väljer .* som leverantör|selects .* as supplier',i['title'],re.I):
        tentative=True
    importance=max(base,round(v['novelty']*.75) if v['matched'] else 0)
    if v['kind']=='Utlicensiering' and re.search(r'(?:up.front|upfront|förskott).{0,45}\d',i['title'],re.I):
        importance=max(importance,85)
    if num(share) and share>0:importance=max(importance,clamp(50+share*3))
    model_ok=bool(v['verified'] and not negative and not tentative and not financing and importance>0)
    first_seen=min(stamp(q['first_seen']) for q in group)
    replay=not (0<=(now-first_seen)/MIN<=10 and 0<=(now-pub)/MIN<=45)
    r=f.get('radar64') or {}
    old=max((a.get('radar64') or {} for _,_,a,_ in variants),key=lambda d:d.get('score',0))
    c=dict(company=company,title=i['title'],url=i.get('url'),ticker=symbol(i),kind=v['kind'],
           published=pub.isoformat(),start=start.isoformat(),seen=first_seen.isoformat(),at=now.isoformat(),
           replay=replay,phase='pre' if start!=pub else 'intraday',segment=f.get('segment') or i.get('segment'),
           risk=risk.get('level') or 'Okänd',warnings=[x['label'] for x in risk.get('flags',[]) if x.get('label')],
           news=importance,base=base,share=share,model_ok=model_ok,restricted=blocked,
           entry=None if blocked else r.get('entry'),old=old.get('score'),why=old.get('reasons',[]),
           diagnostics=v['diagnostics'],sources=[q['title'] for _,q,_,_ in variants],
           verified=v['verified'],ref=None)
    if tentative and 'Preliminärt besked' not in c['diagnostics']:c['diagnostics'].append('Avtalets intäktseffekt är oklar')
    if financing:c['diagnostics'].append('Utspädningsrisk')
    if v['kind']=='Regulatorisk ansökan':c['diagnostics'].append('Ansökan är inte ett marknadsgodkännande')
    if v['kind']=='Patentansökan':c['diagnostics'].append('Ansökan, ännu inget beviljat patent')
    if danger and not c['warnings']:c['warnings'].append('Riskspärr eller ofullständigt riskunderlag')
    # All historical comparisons must have been available before publication.
    prior={}
    for x in cases:
        known=stamp(x.get('available_at'));a=stamp(x.get('anchor')); y=x.get('total') or {}
        if known and a and end(a)<=known<pub and num(y.get('favorable')) and x.get('direction')=='Positiv':
            prior.setdefault((x.get('company'),a.date()),x)
    def impact(xs):
        values=[x['total']['favorable'] for x in xs]
        return clamp(40+12*median(values)) if len(values)>=3 else 45
    own=[x for x in prior.values() if x.get('company')==company]
    similar=[x for x in prior.values() if x.get('phase')==c['phase'] and
             (x.get('segment')==c['segment'] or (x.get('kind') and family(x['kind'])==family(c['kind'])))]
    size=ft.get('market_cap_log');atr=ft.get('atr')
    volatility=clamp(45+(min(12,atr)*3 if num(atr) else 0)+(10-size)*8 if num(size) else 45)
    surprise=v['novelty'] if v['matched'] else max(40,base)
    if re.search('tidigare kommunicer|previously announced',i['title'],re.I):surprise=15
    parts=[surprise,impact(similar),importance,volatility,100 if v['verified'] else 20,impact(own)]
    c.update(parts=dict(zip(WEIGHTS,parts)),history=[len(similar),len(own)])
    c['first']=scenario(c,cases)
    c['move']=clamp(sum(x*w for x,w in zip(parts,WEIGHTS.values()))/100)
    # A conditional upside scenario alone can never authorize a strong alert.
    can_watch=model_ok and not any(q.get('superseded_by') for q in group)
    strong=can_watch and not blocked and r.get('route')=='Stark' and c['first'] and c['first']['close'][1]>0
    c['route']='Stark' if strong else 'Explosiv' if can_watch and c['move']>=75 else 'Bevaka' if (
        v['verified'] and not negative and (v['matched'] or base>=50)) else 'Övrig'
    return c

def preview(c):
    badge='🟢 STARK' if c['route']=='Stark' else '🚀 EXPLOSIV BEVAKNING'
    text=[c['company']+' · '+badge,c['kind']+' · Risk '+c['risk'],
          f"Nyhet {c['news']} · Rörelse {c['move']} · Entré "+(str(c['entry']) if c['entry'] is not None else '–')]
    m=c['first']
    if m:
        text.append(('Villkorat scenario' if c['restricted'] else 'Prognos')+
                    f" från före nyheten · {m['n']} fall")
        text.append(f"Topp {m['peak']:+.1f} % · Stängning {m['close'][1]:+.1f} % · Nedsida {m['down']:+.1f} %".replace('.',','))
    if c['restricted']:text.append('⚠ Endast bevakning · ingen entrésignal')
    return '\n'.join(text+c['warnings'][:2]+[c['title'],c.get('url') or ''])
