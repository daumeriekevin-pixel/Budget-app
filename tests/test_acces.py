import os, sys, tempfile
d = tempfile.mkdtemp()
open(d + "/options.json", "w").write('{"dossier":"b","exiger_nas":false}')
os.environ.update(OPTIONS_FILE=d + "/options.json", SHARE_DIR=d)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import server

name = "BNP Paribas Fortis"
server.need_key = lambda: "k"
server.bank.start = lambda key, n: ("https://x", "s", "2027-07-01")
server.bank.returned = lambda address: ("code", "s")
for partner, cle in ((False, "moi"), (True, "elle")):
    server.bank.open_session = lambda key, code, cle=cle: {"accounts": [{"cle": cle, "uid": cle, "iban": "", "nom": ""}]}
    server.bank_start(name, partner)
    server.bank_code("u")
state = server.link()
assert set(state["banques"]) == {name, name + "|partenaire"}
assert state["slots"] == {"moi": "bnp", "elle": "marine_bnp"}, state["slots"]
for key, slot in (("elle", "bnp"), ("moi", "marine_bnp")):
    try:
        server.bank_slot(key, slot)
        raise AssertionError("refus attendu")
    except ValueError:
        pass
print("OK accès")
