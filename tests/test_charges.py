import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

C = {"id": "a", "nom": "Prêt", "montant": 247.0, "jour": 17, "mois": 0, "mots": ["ALPHA"], "commun": True,
     "seuil": 1, "depuis": "2026-01"}
CFG = {"charges": [C], "vus": []}
tx = lambda date, amount=247.0: {"date": date, "amount": amount, "acc": "bnp", "charge": "a"}
etat = lambda items, month: core.check(items, CFG, month)[0]["etat"]
# Un retard au 1er du mois suivant reste l'échéance d'avant.
items = [tx("2026-12-18"), tx("2026-12-01")]
assert etat(items, "2026-11") == "ok" and etat(items, "2026-12") == "ok"
assert etat([tx("2026-12-17", 260)], "2026-12") == "plus"
assert etat([tx("2026-12-17", 240)], "2026-12") == "moins"
assert etat([tx("2026-12-17"), tx("2026-12-17")], "2026-12") == "double"
assert etat([tx("2026-12-31", 0) | {"charge": None}], "2026-12") == "manque"
assert etat([tx("2026-12-18")], "2027-01") == "avenir"
found = core.alerts([tx("2026-12-17", 260)], CFG, "2027-01-01")
assert [a["sens"] for a in found] == ["contre"] and "défaveur" in core.describe(found[0])
assert not core.alerts([tx("2026-12-17", 260)], {"charges": [C], "vus": [found[0]["cle"]]}, "2027-01-01")
assert core.check([], {"charges": [C | {"mois": 3}], "vus": []}, "2026-12") == []
print("ok")
