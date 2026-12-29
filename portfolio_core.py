"""Private-session portfolio ledger and transparent research signals, v1.0."""
from copy import deepcopy
from datetime import date
import math

VERSION=1
BOOKS=('actual','shadow','ai','index')
BENCH='benchmark'

def number(v, minimum=0):
    n=float(v)
    if not math.isfinite(n) or n<minimum: raise ValueError('Ogiltigt belopp')
    return n

def new_state(assets, cash=0, asof=None):
    asof=asof or date.today().isoformat(); cash=number(cash)
    meta={}; marks={}; pos={}
    for row in assets:
        k=str(row['id']); q=number(row['quantity']); p=number(row['price'],.00000001)
        if k in meta or k==BENCH: raise ValueError('Dubblett/reserverat ID')
        meta[k]={x:row.get(x,'') for x in ('name','symbol','currency','group','theme','unit','note')}
        pos[k]=q; marks[k]={'price':p,'date':asof,'source':'Startvärde (manuellt)'}
    total=cash+sum(pos[k]*marks[k]['price'] for k in pos)
    meta[BENCH]={'name':'Globalt index – VWCE (SEK)','symbol':'VWCE.DE','currency':'EUR','group':'Index','theme':'Global','unit':'indexenhet','note':'Proxy, ackumulerande ETF'}
    return {'version':VERSION,'start':asof,'assets':meta,'marks':marks,'books':{**{k:{'positions':deepcopy(pos),'cash':cash} for k in ('actual','shadow','ai')},'index':{'positions':{},'cash':total}},'start_value':total,'net_flows':0.,'weights':{k:pos[k]*marks[k]['price']/total for k in pos} if total else {},'journal':[],'history':[],'research':{},'candidates':{},'benchmark_pending':True}

def validate(s):
    if not isinstance(s,dict) or s.get('version')!=VERSION: raise ValueError('Fel filversion')
    for k in ('assets','marks','books','weights','journal','history','research','candidates','start','start_value','net_flows','benchmark_pending'):
        if k not in s: raise ValueError('Filen saknar '+k)
    date.fromisoformat(s['start']); number(s['start_value']);
    if not math.isfinite(float(s['net_flows'])): raise ValueError('Fel kapitalflöde')
    if set(s['books'])!=set(BOOKS): raise ValueError('Fel portföljer')
    for b in s['books'].values():
        number(b['cash']);
        for k,q in b['positions'].items():
            if k not in s['assets'] or k not in s['marks']: raise ValueError('Okänt instrument')
            number(q)
    for k,m in s['marks'].items():
        if k not in s['assets']: raise ValueError('Okänt instrument')
        number(m['price'],.00000001); date.fromisoformat(m['date'])
    return s

def total(s,book):
    b=s['books'][book]; return b['cash']+sum(q*s['marks'][k]['price'] for k,q in b['positions'].items())

def mark(s,k,p,day,source):
    if k not in s['assets']: raise ValueError('Okänt instrument')
    date.fromisoformat(day); p=number(p,.00000001)
    old=s['marks'].get(k)
    if old and day<old['date']: return False
    s['marks'][k]={'price':p,'date':day,'source':source}; return True

def trade(s,book,k,side,q,p,fee,day,reason=''):
    if book not in ('actual','ai') or k==BENCH or k not in s['marks']: raise ValueError('Ogiltig affär')
    date.fromisoformat(day); q=number(q,.00000001); p=number(p,.00000001); fee=number(fee)
    b=s['books'][book]; held=b['positions'].get(k,0.)
    if side=='buy':
        if q*p+fee>b['cash']+1e-7: raise ValueError('Otillräcklig kassa – registrera insättning först')
        b['cash']=max(0.,b['cash']-q*p-fee); b['positions'][k]=held+q
    elif side=='sell':
        if q>held+1e-7 or q*p<fee: raise ValueError('Ogiltigt säljbelopp')
        b['cash']+=q*p-fee; b['positions'][k]=max(0.,held-q)
    else: raise ValueError('Okänd affärstyp')
    s['journal'].append({'date':day,'book':book,'type':side,'id':k,'quantity':q,'price':p,'fee':fee,'reason':reason})

def activate_index(s,price,day):
    if not s['benchmark_pending']: return
    if day!=s['start']: raise ValueError('Indexets startkurs måste avse startdatumet')
    mark(s,BENCH,price,day,'Jämförelseindex startkurs'); b=s['books']['index']; b['positions'][BENCH]=b['cash']/price; b['cash']=0.; s['benchmark_pending']=False

def deposit(s,amount,day):
    amount=number(amount,.01); date.fromisoformat(day)
    if s['benchmark_pending']: raise ValueError('Aktivera jämförelseindex före insättning för jämförbara flöden')
    if any(s['marks'][k]['date']!=day for k in (*s['weights'],BENCH)): raise ValueError('Uppdatera alla skugg- och indexkurser för insättningsdagen först')
    for book in BOOKS: s['books'][book]['cash']+=amount
    shadow=s['books']['shadow']
    for k,w in s['weights'].items():
        cost=amount*w; shadow['positions'][k]=shadow['positions'].get(k,0)+cost/s['marks'][k]['price']; shadow['cash']-=cost
    b=s['books']['index']; b['positions'][BENCH]=b['positions'].get(BENCH,0)+amount/s['marks'][BENCH]['price']; b['cash']-=amount
    s['net_flows']+=amount; s['journal'].append({'date':day,'type':'deposit','amount':amount})

def distribution(s,k,per_unit,day):
    if k==BENCH or k not in s['assets']: raise ValueError('Okänt instrument')
    per_unit=number(per_unit,.00000001); date.fromisoformat(day)
    for book in ('actual','shadow','ai'):
        b=s['books'][book]; b['cash']+=b['positions'].get(k,0)*per_unit
    s['journal'].append({'date':day,'type':'distribution','id':k,'per_unit':per_unit})

def snapshot(s,day):
    date.fromisoformat(day)
    if s['benchmark_pending']: raise ValueError('Indexet är inte aktiverat')
    required={k for b in s['books'].values() for k,q in b['positions'].items() if q>0}
    if any(s['marks'][k]['date']!=day for k in required): raise ValueError('Jämförelsen kräver kurser för samma datum i alla portföljer')
    row={'date':day,'net_flows':s['net_flows'],**{b:total(s,b) for b in BOOKS}}
    s['history']=[r for r in s['history'] if r['date']!=day]+[row]; s['history'].sort(key=lambda r:r['date']); return row

def signal(prices):
    """Past returns only; no forecast or probability. At least 126 daily marks."""
    p=[number(v,.00000001) for v in prices]
    if len(p)<127: return None
    r1=p[-1]/p[-22]-1; r3=p[-1]/p[-64]-1; r6=p[-1]/p[-127]-1
    daily=[p[i]/p[i-1]-1 for i in range(len(p)-63,len(p))]; avg=sum(daily)/len(daily); vol=(sum((d-avg)**2 for d in daily)/len(daily))**.5*252**.5
    score=round(max(0,min(100,50+100*(.2*r1+.35*r3+.45*r6)/(1+vol))))
    return {'score':score,'r1':r1,'r3':r3,'r6':r6,'vol':vol}

def combined_score(trend,review):
    """Coverage gate: manually verified fundamental scenario required."""
    if trend is None or not review or not review.get('source') or not review.get('date'): return None
    try:
        if not 0 <= (date.today()-date.fromisoformat(review['date'])).days <= 90: return None
        vals=[number(review[k]) for k in ('quality','valuation','outlook','risk')]
        if any(v>100 for v in vals): return None
    except (ValueError,TypeError,KeyError): return None
    return round(.3*trend['score']+.25*vals[0]+.2*vals[1]+.15*vals[2]+.1*vals[3])
