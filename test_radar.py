from radar import *
import unittest, tempfile


class Pilot(unittest.TestCase):
    def test_parse(self):
        text = 'ticker:"MSFT",datekey:["TTM","2025-01-01"],roic:[.25,-.21],pb:[null,1]'
        a, _ = parse(text, "stocks/msft")
        self.assertEqual(a["TTM"], {"roic": 0.25})
        self.assertEqual(a["2025-01-01"]["roic"], -0.21)
        with self.assertRaises(ValueError):
            parse(text, "stocks/azn")

    def test_missing(self):
        self.assertTrue(all(x is None for x in signals({}, {}, {}).values()))
        self.assertIsNone(ratio(1, 0))
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(analyse("Tele2", Path(d))["issues"])

    def test_nine(self):
        a = dict(
            netinc=20,
            ncfo=22,
            debtnc=1,
            assets=110,
            assetsc=30,
            currentLiabilities=5,
            commonIssued=0,
            revenue=110,
            gp=60,
        )
        b = dict(a, assets=100, netinc=1, debtnc=5, assetsc=10, revenue=90, gp=30)
        self.assertEqual(sum(signals(a, b, b).values()), 9)

    def test_valuation(self):
        self.assertAlmostEqual(scenarios(1 / pv(0.07, 0.1))["required_growth"], 0.07)
        with self.assertRaises(ValueError):
            pv(0.04, 0.02)
        self.assertFalse(scenarios(-0.1))

    def test_dates(self):
        for n in [-1, 8]:
            self.assertTrue(stale(dt.date.today() - dt.timedelta(days=n)))
        self.assertFalse(stale(dt.date.today()))

    def test_gate(self):
        a = {i: dict(issues=[], metrics=dict.fromkeys(FACTORS, i)) for i in range(7)}
        a[6]["issues"] = ["SEC-avvikelse"]
        a[5]["metrics"].pop("roic")
        self.assertEqual(rank(a), [4, 3, 2, 1, 0])
        a[4]["issues"] = ["gammal kurs"]
        self.assertEqual(rank(a), [])
