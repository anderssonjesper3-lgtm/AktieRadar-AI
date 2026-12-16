import unittest
from datetime import datetime,timedelta,timezone
from signal_data_v51 import signal_rows,scan_status,panel_view

class SignalTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,16,13,tzinfo=timezone.utc)
        self.t=(self.now-timedelta(minutes=40)).isoformat()
        self.item={'company':'Test','title':'Order','direction':'Positiv','news_score':85,'event_key':'e','engine_version':'5.0'}
    def test_confirmed_only(self):
        state={'a':{'item':self.item},'b':{'item':dict(self.item,event_key='b'),'pre_alert_sent':self.t}}
        rows=signal_rows(state,self.now)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['item']['event_key'],'b')
    def test_dedup_and_followup(self):
        state={'a':{'item':self.item,'pre_alert_sent':self.t,'momentum_update_sent':self.now.isoformat()},'b':{'item':self.item,'superseded_by':'a','directional_alert_sent':self.t}}
        rows=signal_rows(state,self.now)
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]['sends']),2)
        self.assertEqual(rows[0]['first_sent'].isoformat(),self.t)
    def test_future_and_old(self):
        state={'a':{'item':self.item,'pre_alert_sent':(self.now+timedelta(minutes=1)).isoformat()},'b':{'item':self.item,'pre_alert_sent':(self.now-timedelta(days=2)).isoformat()}}
        self.assertFalse(signal_rows(state,self.now))
    def test_legacy_forecast_not_visible(self):
        i=dict(self.item,potential_v48={'method':'empirical','scenarios':{'low':10,'mid':20,'high':40}})
        row=signal_rows({'a':{'item':i,'pre_alert_sent':self.t}},self.now)[0]
        self.assertIsNone(panel_view(row,self.now)['forecast_prediction'])
    def test_latest_finished(self):
        e={'event':'scan_finished','scan_started':self.t,'seconds':30}
        self.assertEqual(scan_status([e],self.now).isoformat(),(datetime.fromisoformat(self.t)+timedelta(seconds=30)).isoformat())
