import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

CSV = """Nº de séquence;Date d'exécution;Date valeur;Montant;Devise du compte;Numéro de compte;Type de transaction;Contrepartie;Nom de la contrepartie;Communication;Détails;Statut;Motif du refus
1;03/05/2026;03/05/2026;-40,00;EUR;BE00;Carte;;COLRUYT;;;Accepté;
2;04/05/2026;04/05/2026;-25,00;EUR;BE00;Carte;;SECRET SHOP;;;Accepté;
""".encode()


class Partner(unittest.TestCase):
    def test_only_common_costs_leave_her_account(self):
        cfg = json.load(open(os.path.join(os.path.dirname(core.__file__), "defaults.json")))
        cfg["categories"] = [{"nom": "Courses", "mots": ["COLRUYT"]}]
        acc, tx = core.parse(CSV, "marine_bnp")
        self.assertEqual(acc, "marine_bnp")
        self.assertEqual(core.view(tx, cfg), [])
        hers = core.partner_costs(tx, cfg, [])
        self.assertEqual([(t["label"], t["amount"]) for t in hers], [("COLRUYT", 40.0)])

    def test_wrong_slot_is_refused(self):
        with self.assertRaises(ValueError):
            core.parse(CSV, "revolut")


if __name__ == "__main__":
    unittest.main()
