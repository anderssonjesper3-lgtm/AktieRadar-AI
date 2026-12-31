import unittest
from valuation import assess, multiple, implied, scenario


class Valuation(unittest.TestCase):
    def test_constant_growth(self):
        self.assertAlmostEqual(multiple(.02,.10)[0],1.02/.08)
        with self.assertRaises(ValueError):
            multiple(.04,.02)

    def test_reverse(self):
        self.assertAlmostEqual(implied(1/multiple(.07,.09)[0],.09),.07)
        self.assertIsNone(implied(.00001,.1))

    def test_bridge(self):
        self.assertAlmostEqual(scenario(.08/1.02,2,.10,.02)['value_price'],1)

    def test_bank(self):
        v=assess(dict(kind='bank',metrics={'pb':1.5}))
        self.assertAlmostEqual(v['required_roe'],.14)
        self.assertNotIn('scenarios',v)

    def test_incomplete(self):
        self.assertIn('blocked',assess(dict(kind='standard',issues=[])))

    def test_instability(self):
        d='2025-12-31'
        a=dict(kind='standard',issues=[],quarters={d:{}},
               source={k:dict(lastTrailingDate='Dec 31, 2025') for k in
                       ('income-statement','balance-sheet','cash-flow-statement','ratios')},
               annual={str(i):dict(netinc=10,ncfo=11,ebit=13,unleveredFCF=10) for i in range(5)},
               ttm=dict(ebit=13,debt=0,taxrate=.2,unleveredFCF=10),
               metrics=dict(evebit=10,ev=130,marketcap=130,pfcf=13))
        v=assess(a)
        self.assertEqual(len(v['price_cagr']['Bas']),3)
        self.assertAlmostEqual(v['wacc'],.10)
        a['ttm']['unleveredFCF']=1
        self.assertIn('Avvikande',assess(a)['blocked'])
