import unittest
from reaction_curve_v57 import curve_data,curve_html,native_curve_payload,render_reaction_curve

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

    def test_risk_visualization(self):
        r=self.model(risk_reference=True)
        r['total']['adverse_p90']=-9
        html=curve_html(r)
        self.assertIn('Hög risk',html)
        self.assertIn('-9,0 %',html)
        self.assertIn('#F59E0B',html)
        self.assertIn('inte en kursgräns',html)
        b=self.model(peak=-6,close=-3,direction='Negativ')
        b['total']['adverse_p90']=4
        self.assertIn('+4,0 %',curve_html(b))
        self.assertIn('otillräckliga hållpunkter',curve_html({'risk_reference':True}))

    def test_native_image_and_missing_status(self):
        from unittest.mock import Mock
        r=self.model(risk_reference=True)
        r['total']['adverse_p90']=-9
        r['risk_atr_pct']=9.3
        payload=native_curve_payload(r)
        self.assertTrue(payload['svg'].startswith('<svg '))
        self.assertTrue(payload['svg'].endswith('</svg>'))
        self.assertIn('width="644"',payload['svg'])
        self.assertIn('-9,0 %',payload['risk'])
        self.assertIn('9,3 %',payload['warning'])
        ui=Mock()
        self.assertTrue(render_reaction_curve({'company':'Test'},model=r,ui=ui))
        ui.image.assert_called_once_with(payload['svg'],use_container_width=True)
        ui=Mock()
        self.assertFalse(render_reaction_curve({'company':'Test'},model={'status':'Otillräckligt historiskt underlag'},ui=ui))
        ui.image.assert_not_called()
        ui.caption.assert_called_once_with('Kurva saknas: Otillräckligt historiskt underlag')

    def test_first_bar(self):
        self.assertIn('första stapeln',curve_html(self.model(minute=0)))

if __name__=='__main__':unittest.main()
