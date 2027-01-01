import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

CFG = json.load(open(os.path.join(os.path.dirname(core.__file__), "defaults.json"), encoding="utf-8"))
BNP = ("Nº de séquence;Date d'exécution;Montant;Contrepartie;Nom de la contrepartie;Type de transaction;Statut\n"
       "1;02/01/2027;-12,50;;COLRUYT;Carte;Accepté\n2;03/01/2027;100,00;BE00 0000;Alex Test;Virement;Accepté\n").encode()


class CoreTest(unittest.TestCase):
    def test_classement(self):
        account, rows = core.parse(BNP)
        self.assertEqual(account, "bnp")
        items = core.view(rows, CFG)
        self.assertEqual(sorted((i["kind"], i["cat"], i["amount"]) for i in items),
                         [("in", "Autres revenus", 100.0), ("out", "Courses", 12.5)])

    def test_reglages_reclassent(self):
        cfg = {**CFG, "partenaire_nom": "Alex", "partenaire_ibans": ["BE000000"]}
        items = core.view(core.parse(BNP)[1], cfg)
        self.assertIn("Alex", [i["cat"] for i in items])

    def test_limite_de_mot(self):
        self.assertEqual(core.category("Q8 101", CFG), "Carburant et trajets")


if __name__ == "__main__":
    unittest.main()
