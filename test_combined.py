from unittest import TestCase
from monthly import order, replay
from private_plan import allocate, commodity
from research import moat
from evidence import evidence
from context_data import filings, macro
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


class Checks(TestCase):
    def test_inventory(self):
        self.assertAlmostEqual(
            commodity(90, 99, 365, 110, 100, 100, 100, 0.01)["curve"], 0.1
        )

    def test_missing_margin(self):
        self.assertEqual(moat([dict(revenue=20, gp=20)] * 5), {})

    def test_period(self):
        self.assertIn("Ingen", evidence("ASML", {"quarters": {"2026-12-31": {}}})[0])

    def test_guidance(self):
        self.assertIn(
            "inom",
            evidence(
                "ASML",
                {"currency": "EUR", "quarters": {"2026-09-27": {"revenue": 11.7e9}}},
            )[-1],
        )

    def test_macro(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "data"
            f.write_text(
                "day,X\n" + "".join(f"2026-12-{i:02d},{i}\n" for i in range(1, 30))
            )
            self.assertEqual(macro(f, "X", date(2026, 12, 25))[1:], (25, 20))
            with self.assertRaises(ValueError):
                macro(f, "X", date(2027, 2, 1))

    def test_future(self):
        f = dict(
            cik=1,
            filings=dict(
                recent=dict(
                    filingDate=["2026-12-31", "2027-01-03"],
                    form=["4", "4"],
                    accessionNumber=["1", "2"],
                )
            ),
        )
        self.assertEqual(len(filings(f, 1, date(2027, 1, 1))), 1)


class Research(TestCase):
    def setUp(self):
        self.ev = dict(
            signal=dict(date="2027-01-01", ranking=["A", "B"]),
            day="2027-01-04",
            sek=dict(A=300, B=60),
            total_index_sek=100,
        )

    def test_order(self):
        self.assertEqual(order(100, 1000, 1), (9, 901))
        self.assertEqual(order(2000, 1000), (0, 0))

    def test_month(self):
        self.assertEqual(replay([self.ev], 1)[0]["cash"], 100)
        self.assertEqual(replay([self.ev], 2)[0]["cash"], 220)

    def test_timing(self):
        with self.assertRaises(ValueError):
            replay([dict(self.ev, day="2027-01-01")])

    def test_dividend_split(self):
        b = dict(
            self.ev,
            signal=dict(date="2027-02-01", ranking=[]),
            day="2027-02-02",
            sek=dict(A=150),
            dividend=dict(A=10),
            split=dict(A=2),
            total_index_sek=110,
        )
        result = replay([self.ev, b], 1)[-1]
        self.assertEqual(result["value"], 2030)
        self.assertAlmostEqual(result["index"], 2100)

    def test_overlap(self):
        a = dict(id="ETF", target=0.5, value=500, weights={"A": 0.5, "B": 0.5})
        b = dict(id="A", target=0.5, value=0, weights={"A": 1})
        plan = allocate([a, b], 500, {"A": 0.3})
        self.assertEqual(plan["purchases"]["A"], 50)
        self.assertEqual(plan["cash"], 450)

    def test_unknown(self):
        a = dict(id="ETF", value=500, target=1)
        self.assertEqual(allocate([a], 100, {"A": 0.1})["cash"], 100)
