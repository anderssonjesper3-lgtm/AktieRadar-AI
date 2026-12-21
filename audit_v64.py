"""Forward-only 6.4 comparisons. No simulated fill feeds back into a signal."""
from datetime import timedelta
from statistics import median
from forecast_v59 import stamp,anchor,num
from entry_v61 import session,bar_after

MIN=timedelta(minutes=1)
COST=.30
WAITS=(1,2,3,5)

def simulate(at,bars,now):
    day=anchor(at)
    end=day.replace(hour=17,minute=30,second=0,microsecond=0)
    if now<end+30*MIN:return {}
    data=sorted((b for b in bars if b['t'].date()==day.date() and session(b['t'])
                 and b['t']+MIN<=end and b.get('volume',0)>0),key=lambda b:b['t'])
    if not data or data[-1]['t']<end-5*MIN:return {}
    fills={}
    for wait in WAITS:
        first=bar_after(data,max(day,at+wait*MIN))
        if not first:continue
        seq=[b for b in data if b['t']>=first['t']]
        p=first['open']
        if not num(p) or p<=0:continue
        def pct(q):return round(100*(q/p-1),4)
        peak=max(range(len(seq)),key=lambda j:seq[j]['high'])
        path={}
        for minutes in (5,15,30,60):
            target=first['t']+minutes*MIN
            obs=next((b for b in seq if b['t']+MIN==target),None)
            if obs:path[str(minutes)]=round(pct(obs['close'])-COST,4)
        stops={}
        for gap in (1,2,3):
            # Only ratchet after the minute has completed. Respect adverse opening gaps.
            high=p
            exit_price=seq[-1]['close']
            for b in seq:
                floor=high*(1-gap/100)
                if b['low']<=floor:
                    exit_price=min(floor,b['open'])
                    break
                high=max(high,b['high'])
            stops[str(gap)]=round(pct(exit_price)-COST,4)
        fills[str(wait)]=dict(at=first['t'].isoformat(),price=p,net=path,stop=stops,
            peak=pct(seq[peak]['high']),minutes=(seq[peak]['t']-first['t']).total_seconds()/60,
            low=pct(min(b['low'] for b in seq[:peak+1])),close=round(pct(seq[-1]['close'])-COST,4))
    return fills

def collect(records,old,now,fetch,limit=24):
    saved=dict(old)
    jobs=[]
    for r in records:
        f=r.get('first') or {}
        v=f.get('radar64')
        key=r.get('event_key') or r['id']
        if r.get('superseded_by'):
            if saved.get(key,{}).get('id')==r['id']:saved.pop(key)
            continue
        if not v or f.get('source')!='first_scan' or f.get('direction')=='Negativ':continue
        at=stamp(r.get('first_seen'))
        if not at or at>now:continue
        alert=r.get('alert') or {}
        sent=stamp(alert.get('at')) if alert.get('side')=='BULL' else None
        row=saved.get(key,{})
        if row.get('id')!=r['id']:
            row=dict(id=r['id'],company=r['company'],ticker=r.get('ticker'),first=at.isoformat(),
                     score=v['score'],route=v['route'],legacy=v['legacy'],fills={},actual={},last='')
        saved[key]=row
        row['sent']=sent.isoformat() if sent else None
        if len(row['fills'])==4 and (not sent or len(row['actual'])==4):continue
        if not row['ticker'] or now-at>timedelta(days=7):continue
        if now>=anchor(at).replace(hour=18,minute=0,second=0,microsecond=0):jobs.append(row)
    cache={}
    for row in sorted(jobs,key=lambda r:(r['last'],not r['sent'],not r['legacy'],-r['score'])):
        ticker=row['ticker']
        if ticker not in cache:
            if len(cache)>=limit:continue
            try:cache[ticker]=fetch(ticker)
            except Exception:cache[ticker]=[]
        row['last']=now.isoformat()
        for field,start in [('fills','first'),('actual','sent')]:
            if row[start] and len(row[field])<4:
                row[field]={**simulate(stamp(row[start]),cache[ticker],now),**row[field]}
    return saved

def render(snapshot):
    import streamlit as st
    from entry_view_v61 import ledger
    st.subheader('6.4 · Bevakning utan Telegram')
    try:state,_=snapshot()
    except Exception:
        state={}
        st.caption('Kunde inte läsa aktuell bevakning.')
    watch=[]
    for e in state.values():
        i=e.get('item') or {}
        v=(e.get('evaluation_first') or {}).get('radar64') or {}
        if (e.get('superseded_by') or e.get('pre_alert_sent') or e.get('directional_alert_sent')
                or not v or not (v.get('evidence') or v.get('watch') or v['burst']>=75 or v['legacy'])):continue
        watch.append({'Tid':stamp(e['first_seen']).strftime('%d/%m %H:%M'),'Bolag':i['company'],
                      'Händelse':v.get('watch') or ', '.join(v.get('evidence',[])) or i.get('news_type'),
                      'Poäng':v['score'],'Explosivitet':v['burst'],'Filter':' · '.join(v['reasons'])})
    if watch:st.dataframe(watch[::-1],hide_index=True)
    else:st.caption('Inga nya bevakningsfall.')
    st.subheader('Simulerade affärer')
    rows=list(ledger()[0].get('audit64',{}).values())
    if not rows:
        st.caption('Första resultaten kommer efter stängning när minutdata finns.')
        return
    wait=str(st.selectbox('Minuter efter signal',WAITS,index=1))
    outcome=st.selectbox('Utfall',['5 min','15 min','30 min','60 min','Stängning','Glidande 1 %','Glidande 2 %','Glidande 3 %'],index=3)
    def value(r,k):
        f=r[k].get(wait,{})
        if outcome.startswith('Glidande'):return f.get('stop',{}).get(outcome.split()[1])
        if outcome=='Stängning':return f.get('close')
        return f.get('net',{}).get(outcome.split()[0])
    for name,group,key in [('6.3 · tidigare regler',[r for r in rows if r['legacy']],'fills'),
                           ('6.4 · nya regler',[r for r in rows if r['route']!='App'],'fills'),
                           ('Bortvalda',[r for r in rows if r['route']=='App'],'fills'),
                           ('Från skickat Telegram',[r for r in rows if r['sent']],'actual')]:
        vals=[value(r,key) for r in group if num(value(r,key))]
        st.write(f'{name} · {len(vals)}/{len(group)} mätta'+
                 (f' · median {median(vals):+.2f} % · {sum(v>=2 for v in vals)} över eller lika med +2 %' if vals else ''))
    st.caption('Första tre grupperna mäts från upptäckt. Simulerad kostnad 0,30 % för spread och avgifter. Glidande stopp justeras efter avslutad minut. Saknade avslut och kursluckor kan påverka resultatet.')
    data=[]
    for r in sorted(rows,key=lambda x:x['first'],reverse=True):
        f=r['fills'].get(wait,{})
        data.append({'Bolag':r['company'],'Datum':r['first'][:10],'6.4':r['route'],'6.3':r['legacy'],
                     'Netto %':value(r,'fills'),'Telegram %':value(r,'actual'),'Topp %':f.get('peak'),
                     'Min till topp':f.get('minutes'),'Lägsta t.o.m. toppminut %':f.get('low')})
    st.dataframe(data,hide_index=True)
