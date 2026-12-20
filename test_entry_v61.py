from datetime import datetime,timedelta
from copy import deepcopy
from entry_v61 import collect,reprice,simulate,candidates,TZ

t=datetime(2026,12,17,9,0,tzinfo=TZ)
def at(m):return t+timedelta(minutes=m)
def bar(m,p=100):
    return dict(t=at(m),open=p,close=p,high=p+1,low=p-1,volume=100)
def event(score=81,sent=-30):
    f=dict(at=at(sent-1).isoformat(),direction='Positiv',ticker='ABC.ST',
           first60=dict(priority=score,entry_at=at(5).isoformat(),model=dict(max=4,close=3,adverse=1)))
    return dict(id='x',company='ABC',ticker='ABC.ST',event_key='one',
                alert=dict(at=at(sent).isoformat(),side='BULL',forecast_v59=f))

def test_reprice_preserves_source_and_deducts_move():
    alert=event()['alert']
    frozen=deepcopy(alert)
    r=reprice(alert,[bar(5),bar(6,102),bar(7,150)],at(7))
    assert 0<r['current']<81 and round(r['remaining'],2)==1.96 and r['price']==102
    assert reprice(alert,[bar(5),bar(6,104)],at(7))['current']==0
    assert alert==frozen

def test_missing_stale_risk():
    alert=event()['alert']
    for bars,minute in [([],6),([bar(5)],27),([bar(5),bar(6,98)],7),([bar(10)],11),([bar(5)],5)]:
        assert 'current' not in reprice(alert,bars,at(minute))
    alert['risk_v49']={'forecast_hold':True}
    assert 'current' not in reprice(alert,[bar(5)],at(7))

def test_bear_sign():
    alert=event()['alert']
    alert.update(side='BEAR')
    alert['forecast_v59']['direction']='Negativ'
    assert reprice(alert,[bar(5),bar(6,98)],at(7))['remaining']<0

def test_strict_filter_and_first_only():
    assert not list(candidates([event(70),event(85,-20)]))
    bear=event()
    bear['alert']['side']='BEAR'
    assert not list(candidates([bear]))
    assert len(list(candidates([event(71),event(90)])))==1

def test_first_whole_bar_and_close():
    s=next(candidates([event(sent=0.5)]))[1]
    bars=[bar(1,80),bar(2,100),bar(3,101),bar(4,102),bar(509,103)]
    trades=simulate(s,bars,at(550))
    assert [r['price'] for r in trades.values()]==[100,101,102]
    assert trades['1']['ret']==3 and trades['1']['high']==4 and trades['1']['low']==-1
    assert simulate(s,bars[:-1],at(550))=={}
    assert simulate(s,bars,at(500))=={}

def test_pre_open_and_saved_results():
    e=event()
    ledger=collect([e],{},at(560),lambda ticker:[bar(0),bar(509,101)])
    assert len(ledger['one']['fills'])==3
    assert all(f['price']==100 for f in ledger['one']['fills'].values())
    assert collect([e],ledger,at(580),lambda ticker:1/0)==ledger

def test_retry_no_fabricated_fill():
    e=event()
    ledger=collect([e],{},at(560),lambda ticker:[bar(40),bar(509)])
    assert ledger['one']['fills']=={}
    assert collect([e],ledger,at(580),lambda ticker:[bar(0),bar(509)])['one']['fills']
