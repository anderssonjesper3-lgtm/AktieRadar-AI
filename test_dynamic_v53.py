import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from forecast_dynamic_v53 import observation,append_forecast,settle,compare_candidate,settle_intraday
class DynamicTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,16,12,tzinfo=timezone.utc)
        self.at=(self.now-timedelta(minutes=5)).isoformat()
        self.event={'id':'a','at':self.at,'features':{'direction':'Positiv','score':80}}
        self.bundle={'trained_at':(self.now-timedelta(days=1)).isoformat(),'model_id':'m'}
        self.j={'predictions':{},'outcomes':{}}
    def test_observation(self):
        row={'first':{'at':(self.now-timedelta(hours=1)).isoformat()},'published':(self.now-timedelta(hours=2)).isoformat(),'samples':{'x':{'bar_end':self.at,'checked_at':self.now.isoformat(),'change_pct':3,'relative_volume':2}}}
        self.assertIsNotNone(observation(row,self.now))
        row['samples']['x']['checked_at']=(self.now+timedelta(minutes=1)).isoformat()
        self.assertIsNone(observation(row,self.now))
    @patch('forecast_dynamic_v53.predict',return_value={'mid':3})
    def test_immutable_and_no_backdate(self,predict):
        append_forecast(self.j,self.event,'3d','initial',self.bundle,self.now)
        p=next(iter(self.j['predictions'].values()))
        self.assertEqual(p['at'],self.now.isoformat())
        predict.return_value={'mid':8}
        append_forecast(self.j,self.event,'3d','initial',self.bundle,self.now)
        self.assertEqual(p['prediction']['mid'],3)
        self.assertEqual(len(self.j['predictions']),1)
    def test_stale(self):
        self.event['at']=(self.now-timedelta(hours=1)).isoformat()
        append_forecast(self.j,self.event,'3d','initial',self.bundle,self.now)
        self.assertFalse(self.j['predictions'])
    def test_no_promotion_without_future_cases(self):
        self.assertFalse(compare_candidate(self.bundle,self.bundle,[]))
    @patch('forecast_dynamic_v53.predict',return_value={'mid':3})
    def test_no_premature_settlement(self,predict):
        append_forecast(self.j,self.event,'3d','initial',self.bundle,self.now)
        case=dict(id='a',at=self.at,available_at=(self.now+timedelta(days=3)).isoformat(),outcome={'close_pct':2})
        settle(self.j,{'initial':{'3d':[case]}},self.now)
        self.assertFalse(self.j['outcomes'])
        settle(self.j,{'initial':{'3d':[case]}},self.now+timedelta(days=4))
        self.assertEqual(len(self.j['outcomes']),1)
if __name__=='__main__':unittest.main()
