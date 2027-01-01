import base64, json, os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import bank, core


def csv(i, date, v, acc="bnp"):
    return {"id": i, "acc": acc, "date": date, "v": v, "label": "MAGASIN", "iban": "", "type": "", "savings": False}


def raw(ref, date, amount, way="DBIT", name="Magasin X", status="BOOK"):
    return {"entry_reference": ref, "booking_date": date, "status": status, "credit_debit_indicator": way,
            "transaction_amount": {"amount": amount, "currency": "EUR"}, "creditor": {"name": name}}


def api(*rows):
    return bank.identify([t for r in rows if (t := bank.transaction(r, "bnp"))])


class Merge(unittest.TestCase):
    def test_csv_puis_banque_sans_doublon(self):
        db = {"a": csv("a", "2026-12-30", -10.0), "b": csv("b", "2026-12-30", -10.0)}
        rows = [raw("1", "2026-12-31", "10.00"), raw("2", "2026-12-31", "10.00"), raw("3", "2027-01-02", "10.00")]
        self.assertEqual(core.merge(db, api(*rows)), 1)
        self.assertEqual(len(db), 3)
        self.assertEqual(core.merge(db, api(*rows)), 0)
        # Lecture suivante, fenêtre plus courte : seule la dernière revient.
        self.assertEqual(core.merge(db, api(rows[2])), 0)

    def test_banque_puis_csv(self):
        db = {}
        core.merge(db, api(raw("1", "2027-01-05", "25.50")))
        self.assertEqual(core.merge(db, [csv("z", "2027-01-04", -25.5)]), 0)
        self.assertEqual(core.merge(db, [csv("z", "2027-01-04", -25.5)]), 0)
        self.assertEqual(len(db), 1)

    def test_deux_csv_gardent_leurs_operations(self):
        db = {"a": csv("a", "2026-12-30", -10.0)}
        self.assertEqual(core.merge(db, [csv("b", "2026-12-30", -10.0)]), 1)

    def test_format(self):
        t = api(raw("1", "2027-01-05", "12.30", "CRDT"), raw("2", "2027-01-05", "5", status="PDNG"))
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0]["v"], 12.3)


class Token(unittest.TestCase):
    def test_signature_verifiable(self):
        d = tempfile.mkdtemp()
        key = os.path.join(d, "11111111-2222-3333-4444-555555555555.pem")
        pub, sig = os.path.join(d, "pub"), os.path.join(d, "sig")
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", pub], check=True, capture_output=True)
        self.assertEqual(bank.key_file(d), key)
        head, body, signature = bank.token(key).split(".")
        open(sig, "wb").write(base64.urlsafe_b64decode(signature + "=="))
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", pub, "-signature", sig],
                       input=f"{head}.{body}".encode(), check=True, capture_output=True)
        self.assertEqual(json.loads(base64.urlsafe_b64decode(head + "=="))["kid"], os.path.basename(key)[:-4])

    def test_adresse_de_retour(self):
        self.assertEqual(bank.returned("https://localhost/retour?state=s&code=c"), ("c", "s"))
        with self.assertRaises(bank.BankError):
            bank.returned("https://localhost/retour?error=access_denied&state=s")


if __name__ == "__main__":
    unittest.main()
