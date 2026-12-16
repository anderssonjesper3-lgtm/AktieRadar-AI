import unittest
from risk_v49 import assess_risk
from potential_v48 import forecast,view
from news_presentation import compact_view

class RiskTests(unittest.TestCase):
    def item(self):
        return dict(company='Test',published='2026-12-16T09:00:00+00:00',publication_precision='exact',news_type='Produktlansering',direction='Positiv',news_score=55,market_context={'returns':{'20':-75.88},'research':{'daily_risk':{'atr14_pct':26.31,'median_turnover_sek':87954},'health':{'operatingMargins':-3.63785},'expectation':{'unusual_price':True,'unusual_volume':True}}})
    def prior(self,title,pub='2026-12-10T09:00:00+00:00'):
        return dict(company='Test',title=title,published=pub,first_seen=pub)
    def test_factual_risk_without_future(self):
        item=self.item()
        r=assess_risk(item,[self.prior('Teckningsperiod i företrädesemission inleds'),self.prior('Utfall i företrädesemission','2026-12-17T09:00:00+00:00')])
        self.assertEqual(r['level'],'Mycket hög')
        self.assertTrue(r['financing']['unresolved'])
        item['risk_v49']=r
        self.assertEqual(forecast(item,'T.ST',[],{})['method'],'risk_hold')
        self.assertEqual(item['news_score'],55)
        self.assertTrue(any(k=='Risknivå' for k,v in compact_view(item)['key_figures']))
    def test_outcome_closes_unresolved_flag(self):
        r=assess_risk(self.item(),[self.prior('Teckningsperiod i företrädesemission inleds'),self.prior('Utfall i företrädesemission','2026-12-15T09:00:00+00:00')])
        self.assertFalse(r['financing']['unresolved'])
    def test_old_atr_hidden(self):
        item={'potential_v48':{'method':'atr_sensitivity','side':'Positiv','scenarios':{'low':10,'mid':20,'high':40}}}
        self.assertFalse(view(item)['scenarios'])
    def test_missing_not_low_risk(self):
        self.assertEqual(assess_risk({},[])['level'],'Otillräckligt underlag')
