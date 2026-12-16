import unittest
from datetime import datetime,timedelta,timezone
from news_presentation import compact_view,format_alert
from forecast_v50 import forecast
from persist_news_state import merge_entry

class PresentationV50Tests(unittest.TestCase):
    def item(self):
        return {'company':'Test','title':'Testnyhet','news_score':55,'direction':'Positiv','publication_precision':'exact','published':'2026-12-16T08:00:00+00:00','potential_v48':{'method':'empirical','side':'Positiv','scenarios':{'low':10,'mid':20,'high':40},'historical_hit_2pct_count':8,'n':10}}
    def test_old_forecast_never_displayed(self):
        i=self.item()
        v=compact_view(i)
        self.assertIn('Äldre analys',v['forecast_status'])
        self.assertFalse(v['potential'])
        self.assertNotIn('Totalpotential',format_alert(i))
        self.assertNotIn('Historiska ≥2 % från referens',format_alert(i))
    def test_current_prediction_risk_and_staleness(self):
        t=datetime(2026,12,16,10,tzinfo=timezone.utc)
        i=self.item()
        i['forecast_v50']=dict(version='5.0',status='Historiskt validerad modell (stapelproxy)',at=t.isoformat(),phase='initial',validation_n=50,prediction=dict(p_up2=.7,p_down2=.2,mid=3,low=0,high=7,n=100))
        self.assertIsNotNone(compact_view(i,now=t)['forecast_prediction'])
        self.assertIsNone(compact_view(i,now=t+timedelta(minutes=31))['forecast_prediction'])
        i['risk_v49']={'forecast_hold':True,'level':'Hög'}
        self.assertIsNone(compact_view(i,now=t)['forecast_prediction'])
        self.assertIn('risk',compact_view(i,now=t)['forecast_status'])
    def test_bear_labels(self):
        t=datetime(2026,12,16,10,tzinfo=timezone.utc)
        i=self.item();i['direction']='Negativ'
        i['forecast_v50']=dict(version='5.0',status='Historiskt validerad modell (stapelproxy)',at=t.isoformat(),phase='initial',validation_n=50,prediction=dict(p_up2=.7,p_down2=.2,mid=3,low=0,high=7,n=100))
        v=compact_view(i,now=t)
        self.assertEqual(v['forecast_rows'][0][0],'Chans att nå −2 %')
        self.assertEqual(v['forecast_rows'][2][1],'-3,0 %')
    def test_update_requires_available_quote(self):
        i=self.item();t=datetime(2026,12,16,10,tzinfo=timezone.utc)
        f=forecast(i,t.isoformat(),{'bar_end':(t-timedelta(hours=1)).isoformat(),'checked_at':t.isoformat()},cache={})
        self.assertIn('inaktuell',f['status'])
    def test_merge_preserves_newest_update(self):
        a={'first_seen':'2026-12-16T08:00:00+00:00','observations':{},'forecast_update_v50':{'at':'2026-12-16T09:00:00+00:00'}}
        b=dict(a,forecast_update_v50={'at':'2026-12-16T09:05:00+00:00'})
        self.assertEqual(merge_entry(a,b)['forecast_update_v50'],b['forecast_update_v50'])

    def test_rediscovery_does_not_refresh_old_forecast(self):
        from news_followup import preserve_forecast
        initial={'version':'5.0','at':'2026-12-16T08:00:00+00:00','phase':'initial'}
        update={'version':'5.0','at':'2026-12-16T08:30:00+00:00','phase':'update'}
        item={'engine_version':'5.0','forecast_v50':{'version':'5.0','at':'2026-12-16T10:00:00+00:00','phase':'initial'}}
        preserve_forecast(item,{'item':{'forecast_v50':initial},'forecast_update_v50':update})
        self.assertEqual(item['forecast_v50'],update)
        preserve_forecast(item,{'item':{}})
        self.assertNotIn('prediction',item['forecast_v50'])
        self.assertIn('Tidigare upptäckt',item['forecast_v50']['status'])
