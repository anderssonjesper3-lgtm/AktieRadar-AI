from unittest import TestCase
from unittest.mock import patch,Mock
from test_radar_v68 import event,T,CASES
from live_v68 import dispatch,identities,MIN
from signal_data_v51 import signal_rows
from shadow_v68 import collect
import json
from pathlib import Path
from tempfile import TemporaryDirectory

class LiveTests(TestCase):
    def setUp(self):
        self.sender=Mock();self.saved=Mock();self.log=Mock()
        self.seen=set()
    def run_alerts(self,s,started=T,now=T+MIN):
        with patch('live_v68.inputs',return_value=(CASES,{})):
            return dispatch(s,started,self.seen,self.sender,self.saved,self.log,lambda:now)
    def test_confirmed(self):
        s={'1':event('Klaria ansöker om utökat patentskydd','Hög')}
        stats=self.run_alerts(s)
        self.assertEqual(stats['confirmed'],1)
        self.saved.assert_called_once()
        message=self.sender.call_args.args[0]
        for word in ('EXPLOSIV BEVAKNING','Hög','ingen entrésignal','Topp','Stängning'):
            self.assertIn(word,message)
        self.assertEqual(len(signal_rows(s,T+2*MIN)),1)
        with TemporaryDirectory() as d:
            collect(s,T+2*MIN,Path(d),limit=0)
            card=next(iter(json.loads(next(Path(d).glob('*.json')).read_text()).values()))
            self.assertEqual(card['telegram68'],message)
            self.assertEqual(card['at'],(T+MIN).isoformat())
        self.run_alerts(s)
        self.sender.assert_called_once()
    def test_preexisting(self):
        self.run_alerts({'1':event()},T+MIN,T+2*MIN)
        self.run_alerts({'1':event()},T,T+61*MIN)
        self.run_alerts({'1':dict(event(),pre_alert_sent=T.isoformat())})
        self.run_alerts({'1':dict(event(),directional_alert_sent=T.isoformat())})
        self.run_alerts({'1':event('Test avser teckna avtal')})
        self.sender.assert_not_called()
    def test_group(self):
        s={'a':event('Klaria ansöker om utökat patentskydd'),
           'b':event('Klaria submits application for patent protection')}
        self.assertEqual(len(set(identities(s,T).values())),1)
        self.run_alerts(s)
        self.sender.assert_called_once()
        self.run_alerts({'b':event('Klaria submits application for patent protection')})
        self.sender.assert_called_once()
    def test_unconfirmed(self):
        self.sender.side_effect=RuntimeError()
        s={'1':event()}
        self.assertEqual(self.run_alerts(s)['failed'],1)
        self.assertFalse(self.seen)
        self.assertNotIn('pre_alert_sent',s['1'])
        self.saved.assert_not_called()
