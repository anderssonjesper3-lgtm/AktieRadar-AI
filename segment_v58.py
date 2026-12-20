"""Segment-aware news policy. No network calls in the decision path."""
import json,re,math
from pathlib import Path
from functools import lru_cache
from statistics import median
from datetime import datetime, time
from zoneinfo import ZoneInfo
ROOT=Path(__file__).parent
TZ=ZoneInfo('Europe/Stockholm')
SUPPORTED=('Large Cap','OMXS30','Mid Cap','Small Cap','First North')
def eligible(c):
    return c.get('segment_verified') is True and c.get('segment') in SUPPORTED
def label(c):
    return 'OMXS30' if c.get('omxs30') else c.get('segment','Okänd')
def norm(v):
    return re.sub(r'[^a-z0-9]','',str(v).lower())
def augment_config(config):
    """Preserve existing aliases, verified feeds and subsidiary data on promotion."""
    data=json.loads((ROOT/'largecap_universe_v58.json').read_text(encoding='utf-8'))
    companies=[dict(c) for c in config['companies']]
    for new in data['companies']:
        ticker=norm(new['ticker'])
        matches=[i for i,c in enumerate(companies) if norm(c.get('ticker'))==ticker or norm(c.get('name'))==norm(new['name'])]
        if len(matches)==1:
            i=matches[0];old=companies[i]
            companies[i]=dict(old,segment='Large Cap',segment_verified=True,omxs30=new['omxs30'],
                segment_source=new['segment_source'],segment_effective=new['segment_effective'],
                aliases=list(dict.fromkeys(old['aliases']+new['aliases'])))
        elif not matches:
            companies.append(dict(new))
        # Never create a duplicate in an ambiguous match.
    return dict(config,companies=companies,largecap_universe_source=data['source'])

def num(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def stamp(x):
    try:
        d=x if isinstance(x,datetime) else datetime.fromisoformat(str(x).replace('Z','+00:00'))
        return d.astimezone(TZ) if d.tzinfo else None
    except (ValueError,TypeError):return None
def category(item):
    k=str(item.get('news_type','')).lower();t=str(item.get('title','')).lower()
    if 'rapport' in k or re.search(r'delårsrapport|interim report|quarterly report|quarterly results|kvartalsrapport|q[1-4] (?:20\d\d )?results|third.quarter report',t):return 'Rapport'
    if re.search(r'vinstvarning|guidance|prognos|finansiella mål|financial targets',k+' '+t):return 'Prognos/mål'
    if re.search(r'förvärv|avyttr|acqui|merger|fusion|divest',k+' '+t):return 'Förvärv/avyttring'
    if re.search(r'godkänn|klinisk|clinical|fas [123]|phase [123]|regulator|fda|studie',k+' '+t):return 'Regulatoriskt/studie'
    if re.search(r'order|avtal|beställning|contract',k):return 'Order/avtal'
    return 'Strategi'
@lru_cache(maxsize=1)
def historical_cases():
    try:return json.loads((ROOT/'largecap_history_v58.json').read_text(encoding='utf-8'))['cases']
    except (OSError,ValueError,KeyError):return []
def reference(item,cases=None):
    """Point-in-time empirical baseline; both positive and negative releases.
    Never promote this unscored sample to a directional or calibrated forecast.
    """
    s=label(item); pub=stamp(item.get('published'))
    if s not in ('OMXS30','Large Cap') or not pub or item.get('publication_precision')!='exact':return {}
    phase='pre' if pub.time()<time(9) or pub.time()>=time(17,30) or pub.weekday()>=5 else 'intraday'
    case_set=historical_cases() if cases is None else cases
    valid=[r for r in case_set if r.get('segment')==s and r.get('phase')==phase and stamp(r.get('available_at')) and stamp(r['available_at'])<pub and num(r.get('max10'))]
    kind=category(item); same=[r for r in valid if r.get('kind')==kind]
    selected=same if len(same)>=8 else valid
    # One issuer / event day; no duplicated event weight.
    selected=list({(r['ticker'],r['event']):r for r in selected}.values())
    if len(selected)<8:return {'n':len(selected),'status':'Otillräcklig jämförelsehistorik'}
    result={'n':len(selected),'scope':'Samma nyhetstyp och handelstid' if len(same)>=8 else 'Alla nyhetstyper, samma handelstid',
            'status':'Historisk referens – blandade nyhetsriktningar, ej individuell prognos','phase':phase,'windows':{}}
    peaks=[r['peak_minutes'] for r in selected if num(r.get('peak_minutes'))]
    if peaks:result['peak_minutes']=round(median(peaks),1)
    for w in (5,10,15,30):
        g=[r for r in selected if all(num(r.get(k+str(w))) for k in ('max','close','min'))]
        if len(g)<5:continue
        mx,cl,mn=('max'+str(w),'close'+str(w),'min'+str(w))
        result['windows'][str(w)]={'n':len(g),'max_median':round(median(r[mx] for r in g),2),'max_p90':round(sorted(r[mx] for r in g)[max(0,math.ceil(.9*len(g))-1)],2),'close_median':round(median(r[cl] for r in g),2),'adverse_median':round(median(r[mn] for r in g),2),
          'hit2':round(sum(r[mx]>=2 for r in g)/len(g),3),
          'steady':round(sum(r[mx]>=2 and r[cl]>=max(1,r[mx]/2) and r[mn]>=-1 for r in g)/len(g),3)}
    return result

def policy(item):
    """Conservative alert gate. Small-company BUY-side candidates must have
    independently supported same-segment non-explosive reaction and no severe risk.
    BEAR risk alerts remain possible, but are not long entries."""
    seg=label(item); threshold={'OMXS30':50,'Large Cap':50,'Mid Cap':50,'Small Cap':75,'First North':80}.get(seg,100)
    score=item.get('news_score'); side=item.get('direction')
    reasons=[];risk=item.get('risk_v49') or {}; reaction=item.get('reaction_v57') or {}; total=reaction.get('total') or {}
    if seg not in SUPPORTED:reasons.append('Segment ej verifierat')
    if not num(score) or score<threshold:reasons.append('Under segmentets poänggräns')
    if side not in ('Positiv','Negativ'):reasons.append('Ingen entydig riktning')
    if item.get('article_status')!='ok' or not item.get('article_text') or item.get('confidence') not in ('Medel','Hög'):reasons.append('Otillräcklig verifierad artikelanalys')
    if side=='Positiv' and (risk.get('forecast_hold') or reaction.get('risk_reference')):reasons.append('Hög risk – avstår från positiv notis')
    if seg in ('OMXS30','Large Cap') and side=='Positiv' and category(item)=='Order/avtal':
        metrics=item.get('decision_metrics') or {}
        material=metrics.get('annual_revenue_pct',metrics.get('revenue_pct'))
        if not num(material) or material<1:
            reasons.append('Storbolagsorder: ekonomisk betydelse relativt årsomsättningen ej styrkt')
    if seg in ('Small Cap','First North') and side=='Positiv':
        if risk.get('level') in (None,'Otillräckligt underlag'):reasons.append('Riskunderlag saknas')
        if not (total.get('scope')=='Samma segment' and num(total.get('effective_n')) and total['effective_n']>=5 and num(total.get('same_segment_n')) and total['same_segment_n']>=5):reasons.append('Otillräcklig jämförbar segmenthistorik')
        if not (total.get('profile') in ('Gradvis reaktion','Sen reaktion') and num(total.get('sustained_rate')) and total['sustained_rate']>=.5 and num(total.get('expected_close')) and total['expected_close']>=1 and num(total.get('potential')) and total['potential']>=2):reasons.append('Uthållig uppgång ej styrkt av prognos')
        if num(total.get('adverse')) and total['adverse']<=-2:reasons.append('Stor historisk motrörelse')
    return {'version':'5.8','segment':seg,'threshold':threshold,'allowed':not reasons,'reasons':reasons,
            'mode':'Mycket selektiv' if seg=='First North' else 'Selektiv' if seg=='Small Cap' else 'Storbolagsprofil' if seg in ('Large Cap','OMXS30') else 'Ordinarie profil'}

def add_policy(item):
    result=policy(item)
    result['reference']=reference(item)
    item['segment_policy_v58']=result
    return result

def rows(item):
    p=item.get('segment_policy_v58') or {}
    if not p:return []
    out=[('Segment / urval',str(p.get('segment'))+' · '+str(p.get('mode'))+' · '+str(p.get('threshold'))+'p')]
    if item.get('watch62'):
        out=[('Segment / urval',str(p.get('segment'))+' · särskild bevakning 6.2 · uthållighet ej krav')]
    report=item.get('report_v58') or {}
    if report:
        out.append(('Förväntan',report['expectation']))
        if report.get('guidance'):out.append(('Prognosbesked',report['guidance']))
        if report.get('summary'):out.append(('Rapportutfall',report['summary']))
    ref=p.get('reference') or {}; w=(ref.get('windows') or {}).get('10')
    if w:
        out.append(('Historisk +2 % efter 10 min',f"{100*w['hit2']:.0f} % · n={w['n']} (blandade riktningar)"))
        out.append(('Historisk maxrörelse efter 10 min',f"Median {w['max_median']:+.1f} % · 90:e percentil {w.get('max_p90',w['max_median']):+.1f} %"))
        w30=(ref.get('windows') or {}).get('30')
        if w30:out.append(('Efter 30 min',f"Median max {w30['max_median']:+.1f} % · +2 % nåddes i {100*w30['hit2']:.0f} % (n={w30['n']})"))
        out.append(('Historisk uthållighet',f"{100*w['steady']:.0f} % · ej individuell sannolikhet"))
        if num(ref.get('peak_minutes')):out.append(('Historisk mediantid till topp',f"{ref['peak_minutes']:.0f} min · {ref['scope']}"))
    return out

def adjust_largecap(item):
    """Ordinary commercial events require materiality for a large issuer."""
    if label(item) not in ('OMXS30','Large Cap') or item.get('direction')!='Positiv':return
    if category(item)!='Order/avtal' or not num(item.get('news_score')):return
    m=item.get('decision_metrics') or {}; material=m.get('annual_revenue_pct',m.get('revenue_pct'))
    # A routine order is not automatically a large-cap catalyst. Preserve quantified substantial orders.
    if num(material) and material>=1:return
    old=item['news_score'];item['news_score']=min(old,64)
    if item['news_score']!=old:
        item['analysis_signal']='AVVAKTA';item['importance']='Medel'
        item.setdefault('decision_missing',[]).append('Storbolagsorder: ekonomisk betydelse relativt koncernens omsättning ej styrkt (1 % testgräns).')


def visible_alert(entry):
    """App view mirrors delivered, analysed Telegram alerts; rejected news stays in research archive."""
    return bool(entry.get('directional_alert_sent') or entry.get('pre_alert_sent') or entry.get('momentum_update_sent'))
