"""Read-only, forward-in-time outcome audit. Never used to score or send alerts."""
import json, math
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from copy import deepcopy

PATH=Path(__file__).with_name('evaluation_journal.json')
TZ=ZoneInfo('Europe/Stockholm')
def stamp(v):
    try:
        dt=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError,TypeError): return None
def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def snapshot(item,at,source='first_scan'):
    from forecast_v50 import feature_snapshot
    return {'features_v50':feature_snapshot(item),**{k:item.get(k) for k in ('radar64','radar62','news_score','direction','analysis_version','news_type','confidence','analysis_signal','article_status','review_v47','potential_v48','risk_v49','forecast_v50','forecast_v55','forecast_v56','forecast_v59','segment','omxs30','reaction_v57')},'analysis_version':item.get('engine_version') or item.get('analysis_version'),'at':at,'source':source}
def load(path=PATH):
    if not path.exists(): return {'schema':1,'records':{}}
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema')!=1 or not isinstance(data.get('records'),dict): raise ValueError('Invalid evaluation journal')
    return data
def save(data,path=PATH):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(path)
def ingest(data,state,config,source='archive_snapshot'):
    names={c['name']:str(c.get('ticker') or '').replace(' ','-')+'.ST' for c in config['companies'] if c.get('ticker')}
    records=data['records']
    for key,e in state.items():
        i=e.get('item') or {}
        first=e.get('first_seen')
        if not stamp(first): continue
        initial=deepcopy(e.get('evaluation_first') or snapshot(i,first,source))
        row=records.get(key)
        if row is None:
            row=dict(id=key,first_seen=first,first=initial,company=i.get('company'),ticker=names.get(i.get('company')) or (i.get('company_profile') or {}).get('symbol'),title=i.get('title'),url=i.get('url'),published=i.get('published'),publication_precision=i.get('publication_precision'))
            records[key]=row
        elif row['first'].get('source')!='first_scan' and initial.get('source')=='first_scan':
            row['first']=initial
        row['latest']=snapshot(i,i.get('detected_at') or first,'latest_archive')
        row['event_key']=i.get('event_key') or key
        if e.get('superseded_by'): row['superseded_by']=e['superseded_by']
        candidates=[(e.get(s) or {}) for s in ('pre_alert_snapshot','alert_snapshot','momentum_update_snapshot')]
        candidates=[a for a in candidates if stamp(a.get('sent_at'))]
        times=[e.get(s) for s in ('pre_alert_sent','directional_alert_sent','momentum_update_sent') if stamp(e.get(s))]
        if candidates or times:
            first_alert=min([a['sent_at'] for a in candidates]+times,key=stamp)
            matched=next((a for a in candidates if stamp(a['sent_at'])==stamp(first_alert)),{})
            view=matched.get('view') or {}
            alert=dict(at=first_alert,radar64=deepcopy(view.get('radar64')),score=view.get('score'),side=view.get('side'),mode=matched.get('mode'),potential_v48=deepcopy(view.get('potential_v48')),risk_v49=deepcopy(view.get('risk_v49')),forecast_v50=deepcopy(view.get('forecast_v50')),forecast_v55=deepcopy(view.get('forecast_v55')),forecast_v56=deepcopy(view.get('forecast_v56')),forecast_update_v56=deepcopy(view.get('forecast_update_v56')),forecast_v59=deepcopy(view.get('forecast_update_v59') if matched.get('mode')=='MOMENTUM UPPFÖLJNING' else view.get('forecast_v59')),reaction_v57=deepcopy(view.get('reaction_v57')),reaction_update_v57=deepcopy(view.get('reaction_update_v57')),features_v50=deepcopy(view.get('features_v50')))
            if not row.get('alert') or stamp(first_alert)<stamp(row['alert']['at']) or (stamp(first_alert)==stamp(row['alert']['at']) and row['alert'].get('score') is None):
                row['alert']=alert
        samples=row.setdefault('samples',{})
        for slot,o in (e.get('observations') or {}).items():
            if o.get('status')=='OK' and stamp(o.get('bar_end')) and number(o.get('close')) and o['close']>0:
                samples[str(slot)]={k:o.get(k) for k in ('bar_end','close','change_pct','relative_volume','baseline_type','interval_minutes','checked_at','baseline_close','opening_price')}
    return data
def evaluate(data,market,now):
    cutoff=now.astimezone(TZ).date().isoformat()
    symbols=market.get('daily_ohlcv') or {}
    # Use actual observed exchange sessions, not weekday guesses on holidays.
    sessions=sorted({b[0] for bars in symbols.values() for b in bars if len(b)>=4 and b[0]<cutoff})
    for row in data['records'].values():
        t=stamp(row['first_seen']).astimezone(TZ)
        day=t.date().isoformat()
        bars={b[0]:b for b in symbols.get(row.get('ticker'),[]) if len(b)>=4 and b[0]<cutoff and number(b[3]) and b[3]>0}
        out=row.setdefault('outcome',{})
        def put(label,d,prev):
            if d in bars and prev in bars:
                c,p=bars[d][3],bars[prev][3]
                out[label]={'date':d,'close':c,'reference_date':prev,'reference_close':p,'return_pct':round(100*(c/p-1),4),'adjusted':True}
        previous=[d for d in sessions if d<day]
        if day in sessions and previous: put('detection_day',day,previous[-1])
        offhours=t.hour>17 or (t.hour==17 and t.minute>=30) or t.weekday()>=5
        eligible=[d for d in sessions if d>day or (d==day and not offhours)]
        # For a completed weekday without quotes for the ticker, never silently move the anchor.
        if eligible and (day<cutoff) and (row.get('anchor_date') or (sessions and sessions[0]<=day and (now.astimezone(TZ).date()-t.date()).days<=21)):
            anchor=row.get('anchor_date') or eligible[0]
            row['anchor_date']=anchor
            eligible=[d for d in eligible if d>=anchor]
            if not eligible or eligible[0]!=anchor: continue
            prev=[d for d in sessions if d<anchor]
            if prev:
                for offset,label in ((0,'D0'),(1,'D1'),(3,'D3'),(5,'D5')):
                    if offset<len(eligible): put(label,eligible[offset],prev[-1])
        # Intraday returns use internally consistent raw bar prices, never adjusted daily close.
        alert=row.get('alert') or {}
        at=stamp(alert.get('at'))
        samples=sorted((o for o in row.get('samples',{}).values() if stamp(o.get('bar_end'))),key=lambda o:stamp(o['bar_end']))
        if at:
            post=[o for o in samples if stamp(o['bar_end'])>=at+timedelta(minutes=o.get('interval_minutes') or 5)]
            if post:
                p=post[0]['close']
                out['post_alert_proxy']={'reference_time':post[0]['bar_end'],'reference_close':p,'sample_count':len(post),'max_pct':round(100*(max(o['close'] for o in post)/p-1),4),'min_pct':round(100*(min(o['close'] for o in post)/p-1),4)}
        # Separate tradable proxy from total reaction: require multiple distinct bars in same session.
        if at and alert.get('side') in ('BULL','BEAR'):
            sign=1 if alert['side']=='BULL' else -1
            post=sorted({stamp(o['bar_end']):o for o in samples if stamp(o['bar_end'])>=at+timedelta(minutes=o.get('interval_minutes') or 5)}.items())
            if post:
                first_t,first_o=post[0]
                post=[(t,o) for t,o in post if t.astimezone(TZ).date()==first_t.astimezone(TZ).date() and t-first_t<=timedelta(minutes=80)]
                if len(post)>=3 and post[-1][0]-first_t>=timedelta(minutes=25) and now-first_t>timedelta(days=1):
                    returns=[sign*100*(o['close']/first_o['close']-1) for _,o in post]
                    out['trade_proxy_v49']={'reference_time':first_t.isoformat(),'n':len(post),'favorable_pct':round(max(returns),4),'adverse_pct':round(min(returns),4),'hit_2pct':max(returns)>=2}
        # Compare frozen empirical forecast with the same sampled excursion, never a hindsight forecast.
        f=alert.get('potential_v48') or {}
        if f.get('method')=='empirical' and row.get('publication_precision')=='exact' and at and stamp(row.get('published')) and now-at>timedelta(days=1):
            from potential_v48 import excursion
            sign={'Positiv':1,'Negativ':-1}.get(f.get('side'))
            sc=f.get('scenarios') or {}
            x=excursion(samples,stamp(row['published']),now,sign) if sign else None
            if x and all(number(sc.get(k)) for k in ('low','mid','high')):
                out['potential_v48']={'peak_pct':x[0],'adverse_pct':x[1],'mid_error_pct':round(x[0]-sc['mid'],2),'inside_range':sc['low']<=x[0]<=sc['high']}
        gaps=[o for o in samples if number(o.get('opening_price')) and number(o.get('baseline_close')) and o['baseline_close']>0 and o.get('baseline_type')=='publication']
        if gaps:
            o=gaps[0]; out['opening_gap_pct']=round(100*(o['opening_price']/o['baseline_close']-1),2)
        # Explicitly distinguish unknown score and unobserved quote.
        ret=out.get('D0',{}).get('return_pct')
        s=row['first'].get('news_score')
        row['review']=None
        if number(ret) and not row.get('superseded_by'):
            if not row.get('alert') and (s is None or (number(s) and s<65)) and abs(ret)>=2:
                row['review']='Möjlig missad uppgång' if ret>=2 else 'Möjlig missad nedgång'
            elif number(s) and s>=70 and row['first'].get('direction') in ('Positiv','Negativ'):
                aligned=ret if row['first']['direction']=='Positiv' else -ret
                if aligned<2: row['review']='Hög poäng utan bekräftat dagsutfall'
        row['status']='D5 klar' if 'D5' in out else 'D0 klar – följs upp' if 'D0' in out else 'Väntar på avslutad handelsdag/kursdata'
    data['generated_at']=now.isoformat()
    return data
def summarize(data,days=14,now=None):
    now=now or datetime.now(timezone.utc)
    start=(now.astimezone(TZ).date()-timedelta(days=days-1)).isoformat()
    groups={}
    rows=[]
    for row in data['records'].values():
        t=stamp(row.get('first_seen'))
        if not t or t.astimezone(TZ).date().isoformat()<start or row.get('superseded_by'): continue
        rows.append(row)
        d0=row.get('outcome',{}).get('D0')
        if d0 and row.get('ticker'): groups.setdefault((row['ticker'],d0['date']),[]).append(row)
    alerts=[g for g in groups.values() if any(r.get('alert') for r in g)]
    def ret(g): return g[0]['outcome']['D0']['return_pct']
    def directional_hit(g):
        for r in g:
            a=r.get('alert') or {}
            side=a.get('side')
            if side=='BULL' and ret(g)>=2 or side=='BEAR' and ret(g)<=-2:return True
        return False
    missed=[g for g in groups.values() if all(not r.get('alert') and (r['first'].get('news_score') is None or (number(r['first'].get('news_score')) and r['first']['news_score']<65)) for r in g) and abs(ret(g))>=2]
    return dict(rows=rows,groups=len(groups),alerts=len(alerts),hits=sum(directional_hit(g) for g in alerts),missed=len(missed),scored=sum(number(r['first'].get('news_score')) for r in rows))
