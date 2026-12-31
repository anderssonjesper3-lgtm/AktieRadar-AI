import unittest
from review import coverage, incremental, resilience


class ReviewTests(unittest.TestCase):
    def setUp(self):
        rows = {str(i):dict(revenue=100*1.25**i, ebit=20+i*4,
                            equity=100+i*20, debt=25, cashneq=25)
                for i in range(5)}
        self.a = dict(issues=[], annual=rows, ttm=dict(revenue=100,ebit=13,
                      interestExpense=-1,debt=100), metrics=dict(ev=10,marketcap=8),
                      valuation=dict(wacc=.10,fcff_yield=.08,normalized=True,normalized_yield=.06))

    def test_return(self):
        self.assertAlmostEqual(resilience(self.a)['incremental_return'],.15)

    def test_unchanged_capital(self):
        row = dict(equity=100,debt=0,cashneq=0,ebit=25)
        self.assertIsNone(incremental([row]*5))

    def test_shock(self):
        self.assertAlmostEqual(coverage(self.a['ttm']),3)
        self.assertIsNone(coverage({}))

    def test_limits(self):
        r = resilience(self.a)
        self.assertEqual(r['test_growth'],.12)
        self.assertIsNone(r['research_share'])
        self.assertLess(r['higher_rate']['value_price'],r['historical_path']['value_price'])
        self.assertLess(r['conservative']['value_price'],r['higher_rate']['value_price'])

    def test_conflict(self):
        self.a['issues']=['SEC-avvikelse']
        self.assertIn('blocked',resilience(self.a))

    def test_separate_risk(self):
        self.a.update(issues=['saknar yield_fcf'],valuation=dict(blocked='Ingen DCF'))
        r = resilience(self.a)
        self.assertIn('coverage',r)
        self.assertNotIn('higher_rate',r)
