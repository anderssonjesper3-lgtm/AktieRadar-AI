import datetime as dt
import unittest
from unittest.mock import Mock
from sectors import run, compute, read_release, PERIOD

INV = "Investor AB 2026-10-16 Justerade substansvärdet uppgick till 100 mdr kr (400 kr per aktie) per den 30 september 2026. Nettoskuldsättningsgraden uppgick till 2,1 procent per den 30 september 2026"
BANK = "Handelsbankens okt 21, 2026 tredje kvartalet 2026 (andra kvartalet 2026) Kärnprimärkapitalrelationen uppgick till 17,0% Kreditförlustnivån uppgick till 0,00% Räntabiliteten på eget kapital ökade till 13,5% Januari 2,5 procentenheter över myndighetskravet, som minskade till 14,5%"


class SectorTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(kind="investment", close=("2026-12-30",420),
                         source={"ratios":{"lastTradingDay":"Dec 30, 2026"}},
                         currency="SEK",issues=[],quarters={PERIOD:{}},metrics={})
        self.file = Mock()
        self.file.read_text.return_value = INV

    def model(self, today="2026-12-31"):
        return run(self.data,self.file,"quote/sto/INVE.A",dt.date.fromisoformat(today))

    def test_nav(self):
        r=self.model()
        self.assertAlmostEqual(r["breakeven"],.05)
        self.assertLess(r["premium"]["10"],0)

    def test_expiry(self):
        self.data["close"]=("2027-03-01",420)
        self.assertIn("Ny rapport",self.model("2027-03-02")["blocked"])

    def test_new_quarter(self):
        self.data["quarters"]["2026-12-31"]={}
        self.assertIn("blocked",self.model())

    def test_bad_source(self):
        self.file.read_text.return_value = BANK
        self.assertIn("blocked",self.model())

    def test_bank(self):
        f=read_release("bank",BANK)
        r=compute("bank",f,160,1.5)
        self.assertEqual(r["remaining_pp"],.5)
        self.assertAlmostEqual(r["required_roe"]["10"],.14)

    def test_bad_buffer(self):
        with self.assertRaises(ValueError):
            read_release("bank",BANK.replace("17,0","16,0"))

    def test_price(self):
        self.data["close"]=("2026-12-29",420)
        self.assertIn("blocked",self.model())
