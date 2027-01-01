import unittest
from datetime import date
import margin
import engine
from test_engine import row


def sample():
    a=row()
    a.update(kind="standard",currency="USD",close=["2026-12-31",93.24],annual={
        str(i+2021)+"-12-31":dict(fcf=f*1e6,sharesDiluted=4300e6,
            netinc=10400e6,revenue=40000e6) for i,f in enumerate([11258,9534,9747,4741,5296])})
    a["metrics"]["netdebtebitda"]=1.5
    return a


def check(a):
    return margin.evaluate("stocks/ko",a,date(2027,1,1),.2)


class Guards(unittest.TestCase):
    def test_events(self):
        v=check(sample())
        self.assertEqual(len(v["events"]),2)
        self.assertGreater(v["adjusted"],v["reported"])
        self.assertEqual(v["basis"],v["reported"])
        self.assertLess(v["stress_rate"],v["adjusted"])
        self.assertLess(v["slower"],v["adjusted"])

    def test_restatement(self):
        a=sample()
        a["annual"]["2024-12-31"]["fcf"]=10782e6
        with self.assertRaises(ValueError):
            check(a)

    def test_dates(self):
        a=sample()
        self.assertFalse(margin.evaluate("stocks/ko",a,date(2026,12,31),.2)["events"])

    def test_gate(self):
        a=row()
        a["margin_check"]=dict(basis=110,flags=[])
        c=engine.assess(a)
        self.assertFalse(c["passes"])
        self.assertEqual(c["threshold"],88)
        a["margin_check"]=dict(flags=["missing"])
        self.assertFalse(engine.assess(a)["passes"])

    def test_debt(self):
        a=sample()
        a["metrics"]["netdebtebitda"]=3
        self.assertAlmostEqual(check(a)["rate"],.10)
