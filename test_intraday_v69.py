import unittest
from unittest.mock import patch,Mock
from intraday_v69 import BUY,SELL,WAIT,MIN,stamp,first_hits,evaluate,observe,peers
from monitor_v69 import track,simulate,merge

T=stamp('2026-12-23T12:00:00+01:00')
C=dict(company='Test',ticker='TEST',risk='Normal',start=(T-180*MIN).isoformat(),
       published=(T-190*MIN).isoformat(),kind='Order',segment='Mid',phase='pre',
       restricted=False,verified=True,model_ok=True,ref=100)

def bar(t,p=100):
    return dict(t=t,volume=10000,open=p,high=p,low=p,close=p)

def snap(t,p=100):
    return dict(at=t.isoformat(),recorded=t.isoformat(),p=p,restricted=False,
        buy=[99,101],sell=[104,105],floor=99,target=105,expected=103,
        model=dict(first={'2':[13,1,1]},n=15,adequate=True,edge=True,close=3,high=5),
        tech=dict(volume=2,vwap=99,trades=30,liquidity=100000),f=dict(pattern='Stabil uppgång'))

class Intraday(unittest.TestCase):
    def test_completed_only(self):
        r=observe(C,[bar(T-MIN),bar(T,500)],T,[])
        self.assertEqual(r['p'],100)
        self.assertEqual(evaluate(r,T)['status'],WAIT)
    def test_stale(self):
        self.assertEqual(evaluate(snap(T),T+21*MIN,ask=100)['status'],WAIT)
    def test_risk(self):
        self.assertEqual(evaluate(dict(snap(T),restricted=True),T)['status'],WAIT)
    def test_manual(self):
        r=snap(T)
        self.assertEqual(evaluate(r,T)['status'],BUY)
        self.assertEqual(evaluate(r,T,99,101)['status'],WAIT)
        self.assertLess(evaluate(r,T,100,100.2)['top'],evaluate(r,T)['top'])
        self.assertEqual(r['target'],105)
        with self.assertRaises(ValueError):evaluate(r,T,101,100)
    def test_history(self):
        self.assertEqual(peers([dict(known=T)],C,180),[])
        self.assertEqual(first_hits([(1,-2),(2,3)],2,2),'down')
    def test_confirmation(self):
        book={};notify=Mock()
        def step(m,p):
            t=T+m*MIN
            with patch('monitor_v69.observe',return_value=snap(t,p)):
                return track(book,'key',C,[bar(t-MIN,p)],t,[],notify,lambda:None)
        self.assertEqual(step(0,100),'saved')
        self.assertEqual(step(0,100),'unchanged')
        self.assertEqual(step(5,100),'sent')
        self.assertEqual(step(10,101),'saved')
        self.assertEqual(step(15,104),'sent')
        self.assertEqual(step(20,105),'saved')
        self.assertEqual(notify.call_count,2)
        self.assertEqual(set(book['key']['alerts']),{BUY,SELL})
        self.assertEqual(merge(book,book),book)
    def test_declining(self):
        r=dict(snap(T,101.5),target=102)
        self.assertEqual(evaluate(r,T,prior=snap(T-MIN))['status'],SELL)
    def test_simulation(self):
        r=snap(T);r['decision']=evaluate(r,T)
        bars=[bar(T+MIN),bar(T+2*MIN)]
        self.assertEqual(simulate(r,bars)['status'],'Ingen senare handel')
        bars.extend([bar(T+3*MIN),dict(bar(T+4*MIN),low=97,high=105)])
        self.assertEqual(simulate(r,bars)['status'],'Oklar ordning')
