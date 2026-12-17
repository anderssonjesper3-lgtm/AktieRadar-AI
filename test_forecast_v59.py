from datetime import datetime,timedelta
from forecast_v59 import forecast, entry_wait, expectation, TZ
from learn_v59 import measure, build_case, audit

PUB=datetime(2026,12,17,10,38,tzinfo=TZ)
ITEM=dict(ticker='ABC',company='ABC',published=PUB.isoformat(),publication_precision='exact',segment='Large Cap',news_type='Order',direction='Positiv',news_score=78)
def fixture(i,segment='Large Cap',direction='Positiv'):
    return dict(ticker='ABC.ST' if i==0 else f'T{i}.ST',segment=segment,direction=direction,phase='intraday',score=80,kind='Order/avtal',published=f'2026-11-{10+i:02d}T10:38:00+01:00',available_at='2026-12-01T18:00:00+01:00',signal_at=f'2026-11-{10+i:02d}T10:39:00+01:00',entries={'10':dict(entry=f'2026-11-{10+i:02d}T10:50:00+01:00',max=3+i*.2,adverse=.5,close=2.3,peak_minutes=20,path={'15':1,'30':2,'60':2.3})})
def test_entry_wait_and_signal():
    assert entry_wait(PUB,PUB+timedelta(minutes=1))==10
    f=forecast(ITEM,PUB+timedelta(minutes=1),[fixture(i) for i in range(7)],{},[])
    assert f['result']['max']>3 and f['own_n']==1 and f['result']['sustained']==100
    assert len(f['curve'])==4 and f['curve'][1]['mid']==1
def test_reject_future_and_wrong_segment():
    rows=[fixture(i,'Small Cap') for i in range(6)]
    rows+= [dict(fixture(i),available_at='2026-12-18T18:00:00+01:00') for i in range(6)]
    assert 'result' not in forecast(ITEM,PUB+timedelta(minutes=1),rows,{},[])
def test_bear_sign():
    f=forecast(dict(ITEM,direction='Negativ'),PUB+timedelta(minutes=1),[fixture(i,direction='Negativ') for i in range(7)],{},[])
    assert f['curve'][1]['mid']==-1
def test_pre_open_and_consensus():
    pub=PUB.replace(hour=8)
    assert entry_wait(pub,pub+timedelta(minutes=1))==0
    item=dict(ITEM,news_type='Rapport',title='Q3 kvartalsrapport',article_text='Tredje kvartalet',report_v58={'metrics':{'Omsättning':{'actual':110,'evidence':'Nettoomsättning 110 MSEK (100)'}}})
    snap={'at':'2026-12-16T18:00:00+01:00','date':'2026-12-17','revenue':100e6,'currency':'SEK'}
    assert expectation(item,{'snapshots':{'ABC.ST':[snap]}})['comparison']==10
    assert expectation(item,{'snapshots':{'ABC.ST':[dict(snap,at='2026-12-17T11:00:00+01:00')]}})['comparison'] is None
def test_measure_and_audit():
    a=PUB.replace(minute=40)
    bars=[dict(t=a+timedelta(minutes=i*5),open=100,high=104,low=98,close=102,volume=100) for i in range(82)]
    m=measure(bars,a+timedelta(minutes=5))
    assert m['max']==4 and m['adverse']==2 and m['close']==2
    assert m['entry']==(a+timedelta(minutes=5)).isoformat()
    assert audit([dict(raw_up=m,alert=False)])['missed_opportunities']['max_at_least_2']==1
def test_no_fabricated_forecast():
    assert 'result' not in forecast(ITEM,PUB,[],{},[])

def test_late_historical_score_not_used():
    rows=[dict(fixture(i),signal_at=f'2026-11-{10+i:02d}T11:00:00+01:00') for i in range(7)]
    assert 'result' not in forecast(ITEM,PUB+timedelta(minutes=1),rows,{},[])
