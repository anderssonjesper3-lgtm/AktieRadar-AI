import unittest
from datetime import datetime,timedelta,timezone
from forecast_v56 import prepare,estimate,forecast,view,price_features,valid_observation
NOW=datetime(2026,12,16,12,tzinfo=timezone.utc)
def fixture():
    records={};events=[]
    for n in range(40):
        pub=NOW-timedelta(days=30+n)
        score=55 if n<20 else 90
        ret=1 if n<20 else 7
        r=dict(id=str(n),company='C'+str(n),ticker='TEST'+str(n)+'.ST',published=pub.isoformat(),at=pub.isoformat(),publication_precision='exact',
               feature_status='observed_first_scan',features={'direction':'Positiv','kind':'Order','score':score,'amount_revenue':5 if n<20 else 100,'atr':2 if n<20 else 10},
               outcomes={'3d':dict(basis='adjusted_next_session_open',available_at=(pub+timedelta(days=5)).isoformat(),close_pct=ret,max_up_pct=9,max_down_pct=-3,market_adjusted_close_pct=ret-.2)})
        records[str(n)]=r
        events.append(dict(id=str(n),kind='Order',direction='Positiv',features={'record_order':False}))
    return dict(records=records),dict(events=events)
def item(score=55):
    return dict(company='Test',title='Order',news_type='Order',direction='Positiv',news_score=score,published=(NOW-timedelta(minutes=2)).isoformat(),publication_precision='exact',decision_metrics={'revenue_pct':5 if score==55 else 100},market_context={'research':{'daily_risk':{'atr14_pct':2 if score==55 else 10}}})
class IndividualForecastTests(unittest.TestCase):
    def test_individual_inputs_change_prediction(self):
        b,a=fixture();d=prepare(b,a,{})
        low=forecast(item(),NOW,data=d)['horizons']['3d']
        high=forecast(item(90),NOW,data=d)['horizons']['3d']
        self.assertGreater(high['expected'],low['expected'])
        self.assertIn('score',low['features_used'])
    def test_future_and_risk_excluded(self):
        b,a=fixture()
        for r in b['records'].values():r['outcomes']['3d']['available_at']=NOW.isoformat()
        d=prepare(b,a,{})
        self.assertFalse(forecast(item(),NOW,data=d)['horizons'])
        i=item();i['risk_v49']={'forecast_hold':True}
        self.assertIn('hög risk',forecast(i,NOW,data=d)['status'])
    def test_price_features_only_prior_date(self):
        pub=NOW;bars=[[(pub-timedelta(days=n)).date().isoformat(),100,102,98,100+n,100] for n in range(1,21)]
        # build valid prices
        bars=[[r[0],r[4],r[4]+2,r[4]-2,r[4],100] for r in bars]
        f=price_features(bars,pub)
        self.assertEqual(f,price_features(bars+[[pub.date().isoformat(),1000,1001,999,1000,999]],pub))
    def test_no_fake_momentum(self):
        b,a=fixture();d=prepare(b,a,{})
        i=item();pub=NOW-timedelta(minutes=2)
        obs={'status':'OK','baseline_type':'publication','bar_end':(NOW-timedelta(minutes=1)).isoformat(),'checked_at':NOW.isoformat(),'relative_volume':2,'change_pct':1}
        f=forecast(i,NOW,obs,data=d)
        self.assertEqual(f['horizons']['3d']['phase'],'initial')
        self.assertIn('för lite',f['momentum_status'])
    def test_preserve_no_live_claim(self):
        b,a=fixture();i=item();i['forecast_v56']=forecast(i,NOW,data=prepare(b,a,{}))
        v=view(i,NOW)
        self.assertEqual(v['main']['horizon'],'3d')
        self.assertIn('preliminär',v['status'])
if __name__=='__main__':unittest.main()
