import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

CFG = {"mes_noms": ["MOI"], "mes_ibans": ["BE1"], "partenaire_nom": "P", "partenaire_mots": ["ELLE"],
       "partenaire_ibans": [], "employeur": [], "categories": [], "corrections": {}}


class ComptesTest(unittest.TestCase):
    def test_virement_interne_marque_et_hors_total(self):
        t = {"id": "1", "acc": "bnp", "date": "2026-12-28", "v": -10.0, "iban": "", "label": "MOI",
             "type": "", "savings": False}
        r = core.view([t], CFG)
        self.assertEqual((r[0]["int"], r[0]["kind"], r[0]["amount"]), ("perso", "out", 10.0))
        self.assertEqual(core.history(r), {})


if __name__ == "__main__":
    unittest.main()
