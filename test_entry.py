import unittest
from entry import intrinsic, crosscheck


class Entry(unittest.TestCase):
    def test_flat(self):
        self.assertAlmostEqual(intrinsic(2,0,.1,0),20)

    def test_rate(self):
        self.assertLess(intrinsic(2,.05,.09,.02),intrinsic(2,.05,.07,.02))
        with self.assertRaises(ValueError):
            intrinsic(2,.05,.02,.02)

    def test_median(self):
        a=dict(kind="standard",currency="USD",annual={
            str(2020+i):dict(fcf=v,sharesDiluted=2) for i,v in enumerate([2,4,50])})
        self.assertAlmostEqual(crosscheck(a,"USD")["Bas"],intrinsic(2,.05,.09,.02))
        with self.assertRaises(ValueError):
            crosscheck(a,"EUR")
