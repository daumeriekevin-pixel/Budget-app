import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

CFG = {"mes_noms": [], "mes_ibans": [], "partenaire_nom": "", "partenaire_mots": [], "partenaire_ibans": [],
       "employeur": ["ACME"], "categories": [], "corrections": {}}


def tx(date, v, label="ACME SA"):
    return {"id": date + label, "acc": "bnp", "date": date, "v": v, "iban": "", "label": label,
            "type": "", "savings": False}


class PayeTest(unittest.TestCase):
    def test_prime_et_mois_de_paye(self):
        r = {t["date"]: t for t in core.view([
            tx("2026-12-18", 500), tx("2026-12-27", -10, "MAGASIN"),
            tx("2026-12-28", 2000), tx("2026-12-31", -20, "MAGASIN")], CFG)}
        self.assertEqual(r["2026-12-18"]["cat"], "Prime")
        self.assertEqual(r["2026-12-28"]["cat"], "Salaire")
        self.assertEqual(r["2026-12-27"]["month"], "2026-12")
        self.assertEqual(r["2026-12-28"]["month"], "2027-01")
        self.assertEqual(r["2026-12-31"]["month"], "2027-01")


if __name__ == "__main__":
    unittest.main()
