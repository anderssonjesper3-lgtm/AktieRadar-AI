import unittest
from datetime import datetime,timedelta,timezone
from forecast_v50 import training_cases,forecast,predict_all,build_models,walk_forward,feature_snapshot
from forecast_data_v50 import outcome,cases_for
class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2026,12,16,8,0,tzinfo=timezone.utc)
        self.bars=[(self.t+timedelta(minutes=i*5),100,104 if i==2 else 101,97 if i==2 else 99,100,1000) for i in range(13)]
    def test_proxy_and_ambiguous_touch(self):
        o=outcome(self.bars,self.t-timedelta(minutes=1),1,self.t+timedelta(hours=2))
        self.assertEqual(o['entry'],100)
        self.assertEqual(o['favorable_pct'],4)
        self.assertEqual(o['adverse_pct'],-3)
        self.assertEqual(o['first_touch'],'ambiguous')
        self.assertEqual(o['close_returns']['60'],0)
    def test_no_incomplete_or_zero_volume(self):
        self.assertIsNone(outcome(self.bars[:7],self.t-timedelta(minutes=1),1,self.t+timedelta(hours=2)))
        self.assertIsNone(outcome(self.bars[:4]+self.bars[5:],self.t-timedelta(minutes=1),1,self.t+timedelta(hours=2)))
        bad=list(self.bars);bad[3]=bad[3][:-1]+(0,)
        self.assertIsNone(outcome(bad,self.t-timedelta(minutes=1),1,self.t+timedelta(hours=2)))
    def test_no_replayed_features(self):
        r={'id':'x','publication_precision':'exact','published':(self.t-timedelta(minutes=3)).isoformat(),'first_seen':(self.t-timedelta(minutes=1)).isoformat(),'first':{'source':'archive_snapshot'}}
        self.assertEqual(cases_for(r,self.bars,self.t+timedelta(hours=2)),[])
        r['first']['source']='first_scan';r['company']='T'
        self.assertEqual(len(cases_for(r,self.bars,self.t+timedelta(hours=2))),1)
    def cases(self,n):
        rows=[]
        for i in range(n):
            t=self.t-timedelta(days=n-i)
            rows.append(dict(id=str(i),phase='initial',at=t.isoformat(),available_at=(t+timedelta(hours=2)).isoformat(),session=t.date().isoformat(),features=dict(company='T'+str(i%8),kind='Order',direction='Positiv',score=50+i%30),outcome=dict(favorable_pct=3 if i%2 else 1,adverse_pct=-3 if i%3==0 else -1,hit_up2=bool(i%2),hit_down2=i%3==0)))
        return rows
    def test_no_future_and_models(self):
        a=self.cases(100)
        future=dict(a[-1],id='future',available_at=(self.t+timedelta(days=1)).isoformat())
        rows=training_cases(a+[future],self.t.isoformat(),'initial')
        self.assertEqual(len(rows),100)
        p=predict_all({'kind':'Order','direction':'Positiv','score':65},rows,build_models(rows))
        self.assertEqual(set(p),{'A_cohort','B_similarity','C_logistic'})
        self.assertTrue(all(0<=v['p_up2']<=1 for v in p.values()))
        self.assertTrue(all(v['low']<=v['mid']<=v['high'] for v in p.values()))
    def test_gate_and_walk_forward(self):
        item={'published':self.t.isoformat(),'publication_precision':'exact','direction':'Positiv'}
        self.assertNotIn('prediction',forecast(item,(self.t+timedelta(minutes=1)).isoformat(),cache={}))
        r=walk_forward(self.cases(45),'initial')
        self.assertFalse(r['ready'])
        self.assertEqual(r['cases'],45)
    def test_risk_abstention(self):
        item={'published':self.t.isoformat(),'publication_precision':'exact','direction':'Positiv','risk_v49':{'forecast_hold':True}}
        self.assertIn('risk',forecast(item,self.t.isoformat(),cache={})['status'])
