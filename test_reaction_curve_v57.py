import unittest
from reaction_curve_v57 import curve_data,curve_html

class ReactionCurveTests(unittest.TestCase):
    def model(self,peak=7,close=1,minute=15,**kw):
        return dict(anchor='2026-12-17T09:00:00+01:00',direction='Positiv',
                    phase='pre',total=dict(potential=peak,expected_close=close,
                                           peak_minutes=minute))|kw

    def test_quick_retrace(self):
        r=self.model()
        d=curve_data(r)
        self.assertIn('Snabb reaktion',d['profile'])
        self.assertIn('Tydlig rekyl',d['profile'])
        self.assertEqual((d['peak'],d['close'],d['minute']),(7,1,15))
        self.assertIn('+7,0 %',curve_html(r))
        self.assertIn('ej minutprognos',curve_html(r))
        self.assertIn('Föreg. stängning',curve_html(r))
        self.assertIn('Tiden räknas från öppning',curve_html(r))

    def test_sustained(self):
        self.assertIn('Mer uthållig rörelse',curve_data(self.model(close=6,minute=150))['profile'])
        self.assertIn('Sen reaktion',curve_data(self.model(close=6,minute=150))['profile'])

    def test_bear_and_reversal(self):
        r=self.model(peak=-6,close=1,minute=25,direction='Negativ',phase='intraday')
        self.assertIn('Återgång eller vändning',curve_data(r)['profile'])
        self.assertIn('-6,0 %',curve_html(r))
        self.assertIn('Nyhetsrelease',curve_html(r))

    def test_missing_or_inconsistent(self):
        for r in ({},self.model(peak=None),self.model(minute=600),
                  self.model(peak=3,close=6),self.model(peak=0),self.model(minute=float('nan'))):
            self.assertEqual(curve_html(r),'')

    def test_first_bar(self):
        self.assertIn('första stapeln',curve_html(self.model(minute=0)))

if __name__=='__main__':unittest.main()
