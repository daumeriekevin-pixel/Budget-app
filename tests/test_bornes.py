import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import core

CFG = {"categories": [{"nom": "Gros achat", "mots": ["MAGASIN"], "min": 40, "max": 100}, {"nom": "Petit achat", "mots": ["MAGASIN"]}]}
assert core.category("MAGASIN X", CFG, 60) == "Gros achat"
assert core.category("MAGASIN X", CFG, 10) == "Petit achat"
assert core.category("MAGASIN X", CFG, 200) == "Petit achat"
print("ok")
