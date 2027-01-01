import unittest
from unittest.mock import patch
from engine import *


def row(value=1.5):
    today = dt.date.today()
    return dict(
        issues=[],
        score=70,
        close=[str(today), 100],
        source=dict(ratios=dict(lastTradingDay=today.strftime("%b %d, %Y"))),
        metrics=dict(roic=0.15),
        review=dict(coverage=4, margin_floor=0.1, conservative=dict(value_price=1.1)),
        valuation=dict(
            checks=[],
            wacc=0.09,
            normalized=dict(value_price=value),
            scenarios={
                k: dict(value_price=v)
                for k, v in zip(("Stress", "Bas", "Stark"), (0.8, 2, 3))
            },
        ),
    )


class TestMonth(unittest.TestCase):
    def test_duplicates(self):
        def link(t):
            return (
                f'<tr><a href="/quote/sto/{t}/"></a><td class="slw x">Bolag</td></tr>'
            )

        self.assertEqual(len(list(universe(link("A.A") + link("A.B"), "SE"))), 1)
        self.assertFalse(list(universe(link("AZN"), "SE")))

    def test_margin(self):
        self.assertTrue(assess(row(1.25))["passes"])
        self.assertFalse(assess(row(1.24))["passes"])
        self.assertAlmostEqual(assess(row())["threshold"], 120)

    def test_checks(self):
        a = row()
        a["review"]["coverage"] = 2
        self.assertFalse(assess(a)["passes"])
        a["issues"] = ["stale"]
        self.assertIsNone(assess(a))

    def test_dates(self):
        a = row()
        a["close"][0] = "1999-01-01"
        self.assertIsNone(assess(a))

    def test_limit(self):
        self.assertEqual(len(shortlist({str(k): row() for k in range(8)})), 5)
        self.assertEqual(shortlist({}), {})

    def test_order(self):
        self.assertEqual(list(shortlist({"A": row(1.1), "B": row()})), ["B", "A"])

    def test_invalid(self):
        self.assertIsNone(assess(row(-1)))
        a = row()
        a["valuation"] = {"blocked": "missing"}
        self.assertIsNone(assess(a))

    def test_empty(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d, patch(
            "engine.get", side_effect=OSError
        ):
            self.assertEqual(expand(Path(d)), {})

    def test_sector(self):
        self.assertIn("error", quick(("stocks/example", "Demo Bank")))


class DividendTests(unittest.TestCase):
    def test_one_payment(self):
        for reinvest in (True,False):
            self.assertAlmostEqual(total_cagr(.05,.06,1,reinvest),.11)

    def test_reinvestment(self):
        self.assertAlmostEqual(total_cagr(0,.05,5,True),.05)
        self.assertAlmostEqual(total_cagr(0,.05,5),1.25**.2-1)

    def test_missing(self):
        self.assertNotIn("yield",dividend_case({}, "USD"))

    def test_currency(self):
        a = dict(ttm=dict(dps=4),annual={},currency="EUR",kind="standard")
        self.assertNotIn("yield",dividend_case(a,"USD"))

    def test_unsustainable(self):
        a = row()
        a.update(ttm=dict(dps=5,epsdil=4,fcfps=3),annual={},currency="SEK",kind="standard")
        d = dividend_case(a,"SEK")
        self.assertEqual(d["yield"],.05)
        self.assertEqual(len(d["notes"]),2)
        self.assertFalse(d["scenarios"])
