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


def manual_app():
    from datetime import datetime, timezone
    from manual_v62 import render_manual
    now = datetime(2026, 12, 21, 9, 37, tzinfo=timezone.utc)
    item = dict(company='Norion Bank', title='Avtal om kreditfacilitet', direction='Blandad')
    render_manual(dict(item=item, first_sent=now, sends=[(now, {})]), now)


class ManualTests(unittest.TestCase):
    def test_prices(self):
        from manual_v62 import quote
        q = quote('76,30', '76.40', '76,30')
        self.assertAlmostEqual(q['spread'], 0.13098, places=4)
        self.assertEqual(quote('1 234,50','1235')['bid'],1234.5)
        for bid,ask in [('0','10'), ('-1','1'), ('21','20'), ('','1'), ('NaN','10'), ('10','inf'), ('1 2','14')]:
            with self.assertRaises(ValueError):
                quote(bid, ask)

    def test_check(self):
        from manual_v62 import check, quote
        from entry_v61 import TZ
        at=datetime(2026,12,21,10,37,tzinfo=TZ)
        base=at-timedelta(minutes=40)
        a=dict(entry_at=base.isoformat(),priority=82,model=dict(max=4,close=3,adverse=1))
        f=dict(first60=a,direction='Positiv',ticker='ABC.ST')
        view=dict(side='BULL', forecast_v59=f)
        row=dict(item=dict(title='Order',direction='Positiv'),sends=[(at,dict(view=view))])
        def bars(_):
            return [dict(t=base,open=100,close=90)]
        q=quote('101','102','98')
        v=check(row,q,at,bars)
        self.assertEqual(v['price'],102)
        self.assertAlmostEqual(v['remaining'],1.96078,places=4)
        self.assertLessEqual(v['current'],82)
        self.assertNotIn('current',check(row,q,at,lambda _:[]))
        self.assertNotIn('current',check(row,quote('97','98'),at,bars))
        row['item']['title']='Avtal om kreditfacilitet'
        self.assertIn('spärrad',check(row,q,at,bars)['status'])
        row['item'].update(title='Order',risk_v49={'forecast_hold':True})
        self.assertNotIn('current',check(row,q,at,bars))
        row['item'].update(direction='Negativ',risk_v49={})
        view.update(side='BEAR')
        f.update(direction='Negativ')
        self.assertEqual(check(row,quote('98','99'),at,bars)['price'],98)

    def test_form(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_function(manual_app, default_timeout=15).run()
        app.text_input[0].set_value('76,30')
        app.text_input[1].set_value('76,40')
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn('0,13 %',str([m.value for m in app.markdown]))
        self.assertIn('spärrad',str([m.value for m in app.markdown]))
        app.button[1].click().run()
        self.assertFalse(app.exception)
        self.assertNotIn('manual-result',str([m.value for m in app.markdown]))

    def test_saab_result(self):
        from manual_v62 import quote, result_html, check, stamp
        at=stamp('2026-12-21T11:00:00+01:00')
        item=dict(company='Saab',direction='Positiv',published='2026-12-21T10:00:00+01:00',publication_precision='exact')
        obs=dict(status='OK',baseline_type='publication',baseline_close=729.4000244140625,checked_at='2026-12-21T10:27:00+01:00')
        row=dict(item=item,entry=dict(observations={'20':obs}),sends=[(at,dict(view={'side':'BULL'}))])
        q=quote('730','730,2')
        history=[(at,q,check(row,q,at,lambda _:[]))]
        html=result_html(row,history,at)
        for expected in ('Saab','729,4 kr','+0,11 %','Säljkurs','saknade entréprognos'):
            self.assertIn(expected,html)
        q['last']=729.4
        self.assertIn('Senaste avslut mot referens',result_html(row,history,at))
        self.assertIn('Äldre inmatning',result_html(row,history,at+timedelta(minutes=3)))
        obs['baseline_type']='detection'
        self.assertNotIn('Referens före',result_html(row,history,at))

# Run zone and Streamlit regressions in the existing news CI suite.
from test_zone_v63 import ZoneTests
from test_radar_v64 import RadarTests, DayTests
