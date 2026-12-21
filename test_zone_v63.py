import unittest
from datetime import timedelta
from zone_v63 import (stamp, MIN, build, bind, ref_before, compare, evaluate,
                      training_path, audit, attach)
from news_presentation import format_alert,decision_view
from manual_v62 import quote,result_html

pub=stamp('2026-12-21T10:00:00+01:00')
now=pub+3*MIN
item=dict(company='Exempel',title='Order',ticker='EX.ST',segment='Mid Cap',segment_verified=True,
          news_type='Order',news_score=78,article_status='ok',direction='Positiv',
          published=pub.isoformat(),publication_precision='exact',
          risk_v49=dict(level='Låg identifierad'),radar62=dict(burst=74,entry=73))
ref=dict(ref=100,ref_at=pub.isoformat())


def case(n):
    t=pub-timedelta(days=n+3)
    p=dict(elapsed=10,reaction=n/5,close=1.5,adverse=.5,favorable=3)
    return dict(ticker='EX.ST',kind='Order',direction='Positiv',score=80,phase='intraday',
                anchor=t.isoformat(),segment='Mid Cap',available_at=(t+10*MIN).isoformat(),
                total=dict(favorable=4,peak_minutes=30),checkpoints=[p])


cases=[case(n) for n in range(6)]


def bar(n,p=100):
    return dict(t=pub+n*MIN,volume=100,open=p,close=p,high=p+1,low=p-1)


def sample_row():
    z=build(item,now,cases,ref)
    return dict(item=item,sends=[(now,dict(view=decision_view(dict(item,zone63=z))))],first_sent=now)


def ui_demo():
    from test_zone_v63 import sample_row, pub, MIN
    from zone_ui_v63 import brief
    from manual_v62 import render_manual
    import streamlit as st
    row=sample_row()
    st.markdown(brief(row,pub+10*MIN),unsafe_allow_html=True)
    render_manual(row,pub+10*MIN)


class ZoneTests(unittest.TestCase):
    def test_backfill(self):
        from zone_ui_v63 import refresh_reference,entry_lines,zone_for
        row=sample_row()
        v=row['sends'][0][1]['view']
        v['zone63']=build(item,now,cases)
        refresh_reference(row,now,lambda ticker:[bar(0),bar(-10)])
        self.assertNotIn('high',zone_for(row))
        refresh_reference(row,now,lambda ticker:[bar(0,200),bar(-1)])
        self.assertEqual(zone_for(row)['ref'],100)
        self.assertNotIn('ref',v['zone63'])
        self.assertIn('Mitt i spannet',str(entry_lines(row,now)))
        self.assertIn('Stängd testzon',str(entry_lines(row,pub+31*MIN)))
        row.pop('verified_before')
        row['item']=dict(item,risk_v49={'level':'Otillräckligt underlag'})
        row['entry']=dict(observations={'20':dict(status='OK',baseline_type='publication',
                          checked_at=now.isoformat(),baseline_close=63.049999237)})
        refresh_reference(row,now,lambda ticker:[bar(-1)])
        self.assertNotIn('high',zone_for(row))
        self.assertIn('63,05 kr',str(entry_lines(row,now)))
        self.assertNotIn('63,05 kr',str(entry_lines(row,pub)))
        self.assertIn('Riskunderlag saknas',str(entry_lines(row,now)))

    def test_reference(self):
        self.assertEqual(ref_before(pub,[bar(-5),bar(-4,120),bar(0,200)],5)['ref'],100)
        self.assertFalse(ref_before(pub,[bar(-15)],5))
        self.assertFalse(ref_before(pub,[dict(bar(-1),volume=0)]))
        friday=stamp('2026-12-18T17:25:00+01:00')
        self.assertTrue(ref_before(pub-120*MIN,[dict(bar(0),t=friday)],5))
        self.assertFalse(ref_before(pub-120*MIN,[dict(bar(0),t=friday-timedelta(days=1))],5))

    def test_delayed_display(self):
        from unittest.mock import patch
        from zone_ui_v63 import quote_line
        def alert(bars,**changes):
            data=dict(item,**changes)
            with patch('zone_v63.datetime') as clock, patch('zone_v63.history',return_value=cases), \
                 patch('news_followup.quotes',return_value=[]) as fetch, patch('learn_v59.bars_for',return_value=bars):
                clock.now.return_value=now
                attach(data)
                fetch.assert_called_once_with('EX.ST','5m')
            return data
        for changes in ({},{'risk_v49':{'level':'Otillräckligt underlag'}},{'risk_v49':{'forecast_hold':True}}):
            data=alert([bar(-25,90),bar(-20),bar(-4,120),bar(0,200)],**changes)
            z=decision_view(data)['zone63']
            self.assertNotIn('ref',z)
            self.assertNotIn('high',z)
            self.assertEqual(z['quote_before']['ref'],100)
            self.assertIn('09:45',quote_line(z)[1])
            self.assertIn('Fördröjd kurs',format_alert(data))
            self.assertIn('09:45',format_alert(data))
        self.assertIn('high',alert([bar(-5)])['zone63'])
        self.assertIn('Kurs saknas',format_alert(alert([bar(-30),bar(-1)])))
        self.assertTrue(alert([bar(-25)])['zone63']['quote_before'])

    def test_dedup_and_cutoff(self):
        data=cases[:5]+[cases[0],dict(case(8),available_at=pub.isoformat()),dict(case(9),phase='pre')]
        self.assertEqual(build(item,now,data,ref)['n'],5)
        self.assertNotIn('high',build(item,now,data,ref))
        self.assertNotIn('high',build(item,now,cases))
        self.assertNotIn('high',build(item,pub+31*MIN,cases,ref))
        for change in (dict(direction='Negativ'),dict(title='Nytt kreditavtal'),dict(risk_v49={'forecast_hold':True}),
                       dict(publication_precision='day'),dict(segment_verified=False)):
            self.assertNotIn('high',build(dict(item,**change),now,cases,ref))

    def test_levels(self):
        z=build(item,now,cases,ref)
        self.assertEqual(z['scope'],'Bolaget')
        self.assertTrue(100<=z['low']<z['high']<z['target'])
        self.assertIsNone(compare(z,101,now))
        for ask,label in [(99,'Under zonen'),(100.5,'Inom zonen'),(102,'Över zonen')]:
            self.assertEqual(compare(z,ask,pub+10*MIN)[0],label)
        self.assertIsNone(compare(z,100.5,pub+15*MIN))
        msg=format_alert(dict(item,zone63=z))
        self.assertIn('Testzon',msg)
        self.assertIn('Mål',msg)
        self.assertLess(len(msg),260)
        self.assertIn('Inom zonen',result_html(sample_row(),[(pub+10*MIN,quote('99','100,50'),{})],pub+10*MIN))
        self.assertNotIn('Inom zonen',result_html(sample_row(),[(pub+10*MIN,quote('99','100,50'),{})],pub+14*MIN))

    def test_peers(self):
        peers=[dict(case(i),ticker=str(i)) for i in range(10)]
        self.assertEqual(build(item,now,peers,ref)['scope'],'Liknande nyheter')
        self.assertIn('Segment',build(item,now,[dict(c,kind='Rapport') for c in peers],ref)['scope'])
        bad=[dict(c,checkpoints=[dict(c['checkpoints'][0],close=-1)]) for c in cases]
        self.assertNotIn('high',build(item,now,bad,ref))

    def test_audit(self):
        z=build(item,now,cases,ref)
        end=pub+500*MIN
        seq=[bar(3,102),bar(8,100.5),bar(14,104),bar(449,103)]
        self.assertIsNone(evaluate(z,now,seq,now))
        result=evaluate(z,now,seq,end)
        self.assertTrue(result['entered'] and result['hit'])
        self.assertGreater(result['net'],result['direct'])
        self.assertFalse(evaluate(z,now,[seq[0]]+seq[2:],end)['entered'])
        entry=dict(item=item,alert_snapshot=dict(sent_at=now.isoformat(),view={'zone63':z}))
        self.assertEqual(len(audit({'a':entry,'b':entry},{},end,lambda _:seq)),1)
        seq=[bar(i,100+i*.01) for i in range(-5,450,5)]
        self.assertTrue(training_path(dict(item,score=78,kind='Order',signal_at=now.isoformat()),seq,end)['checkpoints'])

    def test_manual_reference(self):
        row=sample_row()
        row['sends'][0][1]['view']['zone63']=build(item,now,cases)
        q=quote('100.4','100.5')
        at=pub+9*MIN
        self.assertIn('Referens saknas',result_html(row,[(at,q,{})],at))
        q['manual_ref']=100
        html=result_html(row,[(at,q,{})],at)
        self.assertIn('Inom zonen',html)
        self.assertIn('manuellt angiven',html)
        self.assertNotIn('high',row['sends'][0][1]['view']['zone63'])

    def test_app(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_function(ui_demo,default_timeout=15).run()
        self.assertFalse(app.exception)
        app.text_input[0].set_value('100,40')
        app.text_input[1].set_value('100,50')
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn('Inom zonen',str([m.value for m in app.markdown]))
