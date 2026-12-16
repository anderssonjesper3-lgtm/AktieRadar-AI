import unittest
from datetime import datetime,timezone,timedelta
from forecast_v53 import cases_for,train_before,evaluate,forecasts
class Forecast53Tests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,16,12,tzinfo=timezone.utc)
        self.r=dict(id='a',company='A',at='2026-12-01T10:00:00+00:00',published='2026-12-01T09:55:00+00:00',feature_status='observed_first_scan',features={'direction':'Negativ','score':80,'company':'A'},outcomes={'3d':{'available_at':'2026-12-04T17:00:00+00:00','max_up_pct':3,'max_down_pct':-7,'close_pct':-4}})
    def test_bear_sign(self):
        c=cases_for({'records':{'a':self.r}},'3d',self.now)[0]
        self.assertEqual(c['outcome']['favorable_pct'],7)
        self.assertEqual(c['outcome']['adverse_pct'],-3)
        self.assertEqual(c['outcome']['close_pct'],4)
    def test_no_future_labels(self):
        c=cases_for({'records':{'a':self.r}},'3d',self.now)
        self.assertFalse(train_before(c,datetime(2026,12,3,tzinfo=timezone.utc)))
        self.assertEqual(len(train_before(c,self.now)),1)
    def test_exclude_unverified(self):
        self.r['feature_status']='unverified'
        self.assertFalse(cases_for({'records':{'a':self.r}},'3d',self.now))
    def test_small_sample(self):
        self.assertFalse(evaluate([])['ready'])
    def test_models(self):
        rows=[]
        for i in range(40):
            rows.append(dict(features={'company':str(i),'kind':'Order','direction':'Positiv','score':70+i%10},outcome={'favorable_pct':3,'adverse_pct':-1,'close_pct':1,'hit_up2':True,'hit_down2':False}))
        p=forecasts(rows[0]['features'],rows,{})
        self.assertAlmostEqual(p['A_cohort']['expected_close'],1)
        self.assertEqual(p['B_similarity']['mid'],3)
        self.assertFalse(forecasts({'direction':'Negativ'},rows,{}))
if __name__=='__main__':unittest.main()
