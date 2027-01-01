import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core


class SoldeTest(unittest.TestCase):
    def test_solde_suit_les_operations(self):
        tx = lambda d, v: {"acc": "bnp", "date": d, "v": v, "savings": False}
        r = core.balances([tx("2027-01-01", -5), tx("2027-01-02", -10), tx("2027-01-03", 100)],
                          {"bnp": {"montant": 50.0, "date": "2027-01-01"}})
        self.assertEqual(r["bnp"]["montant"], 140.0)


if __name__ == "__main__":
    unittest.main()
