import unittest
from datetime import datetime, timedelta, timezone
from forecast_v55 import forecast,view,audit
from news_presentation import format_alert
NOW=datetime(2026,12,16,12,tzinfo=timezone.utc)
def item(direction='Positiv'):
    return dict(company='Test',title='Testorder',news_type='Order',direction=direction,news_score=64,publication_precision='exact',published=(NOW-timedelta(minutes=2)).isoformat())
def fixture(direction='Positiv',n=15):
    records={}; by={}
    for i in range(n):
        t=NOW-timedelta(days=40+i)
        mid=3 if direction=='Positiv' else -3
        r=dict(id=str(i),company='C'+str(i),at=t.isoformat(),published=t.isoformat(),publication_precision='exact',feature_status='historical_retrieval_not_point_in_time',
               outcomes={'5d':dict(basis='adjusted_next_session_open',available_at=(t+timedelta(days=7)).isoformat(),close_pct=mid,max_up_pct=8,max_down_pct=-8,market_adjusted_close_pct=mid-.5)})
        records[str(i)]=r;by[str(i)]=dict(kind='Order',direction=direction)
    return {'records':records},by
class ForecastTests(unittest.TestCase):
    def test_terminal_not_max(self):
        i=item();i['forecast_v55']=forecast(i,NOW,fixture())
        v=view(i,NOW)
        self.assertEqual(v['best']['median_close'],3)
        self.assertEqual(v['best']['max_favorable'],8)
        self.assertEqual(v['best']['n'],15)
        self.assertIn('+3,0 %',format_alert(i))
        self.assertIn('ej validerad',format_alert(i))
    def test_bear_sign(self):
        i=item('Negativ');i['forecast_v55']=forecast(i,NOW,fixture('Negativ'))
        self.assertEqual(view(i,NOW)['best']['close_text'],'-3,0 %')
        self.assertEqual(view(i,NOW)['best']['max_favorable'],-8)
    def test_no_future_or_duplicates(self):
        b,a=fixture(n=8)
        b['records']['0']['duplicate']=True
        b['records']['1']['outcomes']['5d']['available_at']=NOW.isoformat()
        b['records']['2']['company']=b['records']['3']['company']
        f=forecast(item(),NOW,(b,a))
        self.assertEqual(f['horizons']['5d']['n'],5)
        i=item();i['forecast_v55']=f
        self.assertIsNone(view(i,NOW)['best'])
    def test_risk_unknown_and_direction_change(self):
        i=item();i['risk_v49']={'forecast_hold':True}
        self.assertFalse(forecast(i,NOW,fixture())['horizons'])
        i=item();i['forecast_v55']=forecast(i,NOW,fixture());i['direction']='Negativ'
        self.assertFalse(view(i,NOW)['rows'])
    def test_nonaligned_return_not_flipped(self):
        b,a=fixture()
        for r in b['records'].values():r['outcomes']['5d']['close_pct']=-1
        i=item();i['forecast_v55']=forecast(i,NOW,(b,a))
        self.assertIsNone(view(i,NOW)['best'])
        self.assertEqual(view(i,NOW)['rows'][0]['close_text'],'-1,0 %')
    def test_score_near_only_if_sufficient(self):
        b,a=fixture(n=20)
        for k,r in b['records'].items():
            r['feature_status']='observed_first_scan';r['features']={'kind':'Order','direction':'Positiv','score':64 if int(k)<13 else 90}
        f=forecast(item(),NOW,(b,a))
        self.assertEqual(f['horizons']['5d']['n'],13)
        self.assertIn('Poängnära',f['horizons']['5d']['method'])
    def test_audit_no_retroactive_forecasts(self):
        b,a=fixture()
        self.assertEqual(audit(b,{'records':{}})['5d']['n'],0)
if __name__=='__main__':unittest.main()

class Intraday120Tests(unittest.TestCase):
    def test_120_requires_complete_bars(self):
        from forecast_data_v50 import outcome
        start=NOW.replace(hour=9,minute=0)
        anchor=start-timedelta(minutes=2)
        bars=[(start+timedelta(minutes=5*i),100,104,97,103,10) for i in range(24)]
        short=outcome(bars[:12],anchor,1,NOW)
        long=outcome(bars,anchor,1,NOW)
        self.assertNotIn('120',short['close_returns'])
        self.assertEqual(long['close_returns']['120'],3)
        self.assertEqual(long['favorable_pct'],short['favorable_pct'])

class LegacyReferenceTests(unittest.TestCase):
    def test_broad_reference_no_main_target(self):
        b,a=fixture(n=15)
        for e in a.values():e['kind']='Produktlansering'
        i=item();i['forecast_backfill_v55']=forecast(i,NOW,(b,a),reference_only=True)
        v=view(i,NOW)
        self.assertEqual(v['rows'][0]['scope'],'broad_reference')
        self.assertIsNone(v['best'])
        self.assertIn('bred historisk',v['status'])
    def test_risk_reference_does_not_override_hold(self):
        i=item();i['risk_v49']={'forecast_hold':True}
        self.assertFalse(forecast(i,NOW,fixture())['horizons'])
        i['forecast_backfill_v55']=forecast(i,NOW,fixture(),reference_only=True)
        v=view(i,NOW)
        self.assertTrue(v['rows'])
        self.assertIsNone(v['best'])
        self.assertIn('hög risk',v['status'])
        self.assertIn('Avstår prognos',format_alert(i))
