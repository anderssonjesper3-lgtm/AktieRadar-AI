import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from copy import deepcopy
from monitor_v70 import learn,advance,merge,judge,save,relative,run,read
from pattern_v70 import stamp,MIN,dtw,forecast

T=stamp('2026-12-23T09:00:00+01:00')
C=dict(start=T.isoformat(),published=(T-30*MIN).isoformat(),kind='Order',company='Test',
       news=65,segment='Mid',restricted=False,model_ok=True,phase='pre',ref=100,title='Test',route='Bevaka')
H=[dict(start=0,phase='pre',known=T-(i+1)*1440*MIN,company='Test' if i==0 else str(i),
        kind='Order',segment='Mid',seq=[(m,100+m*.01) for m in range(1,511)]) for i in range(12)]
R=dict(at=(T+30*MIN).isoformat(),p=100.3,ref=100,restricted=False,tech=dict(volume=2,vwap=100),
       f=dict(delta={'15':.2}),model=dict(path=[[510,0,1,2]],close=1))
D=dict(snapshots=[R],line=[[(T+m*MIN).isoformat(),100+m*.01] for m in range(1,511)])

class Patterns(unittest.TestCase):
    def test_distance(self):
        self.assertEqual(dtw([1,2,3,4],[1,2,3,4]),0)
        self.assertIsNone(dtw([1,2],[1,2]))
        self.assertGreater(dtw([1,2,3,4],[4,3,2,1]),0)
    def test_preopen(self):
        s=forecast(C,H,T-20*MIN)
        self.assertEqual((s['t'],s['path'][-1][0],s['same'],s['kind']),(0,510,1,12))
        self.assertAlmostEqual(s['close'],5.1)
        self.assertIsNone(forecast(C,H,T-31*MIN))
    def test_future_excluded(self):
        self.assertIsNone(forecast(C,[dict(x,known=T) for x in H],T))
        self.assertIsNone(forecast(C,H[:2],T))
        self.assertIsNone(forecast(dict(C,model_ok=False),H,T))
    def test_update(self):
        card=dict(versions=[])
        advance(card,C,{},H,T,[],{})
        original=deepcopy(card)
        for i in (32,35):
            advance(card,C,D,H,T+i*MIN,[],{})
        self.assertEqual(len(card['versions']),2)
        self.assertEqual(original['versions'][0],card['versions'][0])
        s=card['versions'][1]
        self.assertEqual(s['shapes'],12)
        self.assertEqual(s['t'],30)
        self.assertEqual(s['old'],1)
        self.assertEqual(merge({'a':card},{'a':original})['a'],card)
        advance(card,C,dict(D,closed=105.1),H,T+550*MIN,[],{})
        self.assertEqual(len(card['results']),2)
        self.assertAlmostEqual(card['results'][s['recorded']]['old'],abs(100*(105.1/100.3-1)-1))
    def test_stale(self):
        card=dict(versions=[])
        advance(card,C,D,H,T+60*MIN,[],{})
        self.assertEqual(len(card['versions']),1)
        self.assertTrue(card['versions'][0]['late'])
        self.assertIsNone(judge(card['versions'][0],[(10,110)],100))
    def test_quote_cutoff(self):
        a,b=dict(versions=[]),dict(versions=[])
        advance(a,C,D,H,T+31*MIN,[],{})
        advance(b,C,dict(D,line=D['line'][:30]),H,T+31*MIN,[],{})
        self.assertEqual(a,b)
    def test_index(self):
        self.assertAlmostEqual(relative([(5,100),(20,101)],20),1)
        self.assertIsNone(relative([(5,100),(30,101)],20))
    def test_learn(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            s=dict(pattern='A',recorded='1')
            data=dict(a=dict(company='X',versions=[s,s],results={'1':dict(raw=.1,old=2)}))
            save(root/'pattern70_2026-12-23.json',data)
            self.assertEqual(learn(root,T.date()),{})
            weight,n=learn(root,(T+1440*MIN).date())['A']
            self.assertEqual(n,1)
            self.assertGreater(weight,.55)
    def test_run(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            save(root/'shadow68_2026-12.json',dict(a=C))
            save(root/'intraday69_2026-12-23.json',dict(a=D))
            def offline(now):raise TimeoutError
            from unittest.mock import patch
            with patch('monitor_v70.histories',return_value=deepcopy(H)):
                for i in (1,0):
                    result=run(root,lambda:T+32*MIN,offline)
                    self.assertEqual(result['updated'],i)
                    self.assertEqual(result['failed'],0)
                self.assertEqual(len(read(root/'pattern70_2026-12-23.json')['a']['versions']),2)
