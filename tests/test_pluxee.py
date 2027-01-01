import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import pluxee

HEADER = '''<ul><li><a href="/fr/x?type=LUNCH"><span>Repas</span><span class="balance--price">42,50 €</span></a></li>
<li><a href="/fr/x?type=ECO"><span class="balance--price">0,00 €</span></a></li></ul>'''
TABLE = '''<div class="transactions-list--table"><div><table><thead><tr><th>Date</th></tr></thead><tbody>
<tr><td class="views-field views-field-date">02.03.2030</td><td class="views-field views-field-description">Magasin
 Exemple</td><td class="views-field views-field-detail">Paiement</td><td class="views-field views-field-amount"><span>-12,30 €</span></td></tr>
</tbody></table></div></div>'''


class Pages(unittest.TestCase):
    def test_soldes(self):
        self.assertEqual(pluxee.Page(HEADER).soldes, {"LUNCH": 42.5, "ECO": 0.0})

    def test_operations(self):
        page = pluxee.Page(HEADER + TABLE)
        self.assertTrue(page.table)
        self.assertEqual(pluxee.operations(page.rows),
                         [{"date": "2030-03-02", "montant": -12.3, "label": "Magasin Exemple", "detail": "Paiement"}])

    def test_montants(self):
        self.assertEqual(pluxee.amount("1.234,56 EUR"), 1234.56)
        self.assertEqual(pluxee.amount("+8.00 €"), 8.0)
        self.assertRaises(pluxee.PluxeeError, pluxee.amount, "—")


if __name__ == "__main__":
    unittest.main()
