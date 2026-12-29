import unittest
from portfolio_core import *

class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.s=new_state([{'id':'a','name':'Test','quantity':10,'price':100}],100,'2026-01-02')
        activate_index(self.s,100,'2026-01-02')
    def test_isolation_and_fees(self):
        trade(self.s,'actual','a','sell',2,100,5,'2026-01-02')
        self.assertEqual(total(self.s,'actual'),1095)
        self.assertEqual(total(self.s,'shadow'),1100)
        self.assertEqual(total(self.s,'ai'),1100)
        self.assertEqual(total(self.s,'index'),1100)
    def test_flows_and_snapshot(self):
        deposit(self.s,110,'2026-01-02')
        self.assertEqual(self.s['net_flows'],110)
        for b in BOOKS: self.assertAlmostEqual(total(self.s,b),1210)
        self.assertEqual(snapshot(self.s,'2026-01-02')['actual'],1210)
        mark(self.s,'a',110,'2026-01-05','test')
        with self.assertRaises(ValueError): snapshot(self.s,'2026-01-05')
    def test_invalid(self):
        with self.assertRaises(ValueError): trade(self.s,'actual','a','buy',2,100,1,'2026-01-02')
        with self.assertRaises(ValueError): trade(self.s,'actual','a','sell',100,100,0,'2026-01-02')
        with self.assertRaises(ValueError): mark(self.s,'a',float('nan'),'2026-01-02','test')
        self.assertFalse(mark(self.s,'a',100,'2026-01-01','test'))
        self.assertIs(validate(self.s),self.s)
    def test_signal(self):
        self.assertIsNone(signal([1]*100))
        self.assertEqual(signal([1]*150)['score'],50)
        self.assertGreater(signal([1+i/100 for i in range(150)])['score'],50)
        self.assertIsNone(combined_score(signal([1]*150),{}))
    def test_distribution(self):
        distribution(self.s,'a',2,'2026-01-02')
        self.assertEqual(total(self.s,'actual'),1120)
        self.assertEqual(total(self.s,'index'),1100)
if __name__=='__main__': unittest.main()
