import datetime, json, os, sys, tempfile
d = tempfile.mkdtemp()
open(d + "/options.json", "w").write('{"dossier":"b","exiger_nas":false}')
os.environ.update(OPTIONS_FILE=d + "/options.json", SHARE_DIR=d, SUPERVISOR_TOKEN="x")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "budget"))
import server

now = datetime.datetime.now() - datetime.timedelta(days=1)
def op(i, acc, city):
    return {"id": i, "acc": acc, "v": -10, "date": now.date().isoformat(), "label": "MAGASIN",
            "detail": f"NUMERO 1111 22XX XXXX 3333 MAGASIN {city} {now:%d/%m/%Y %H:%M}", "savings": False}
server.save("budget.json", {"tx": {i: op(i, a, c) for i, a, c in
    (("ok", "bnp", "NAMUR"), ("loin", "bnp", "ARLON"), ("commun", "commun", "NAMUR"), ("elle", "marine_bnp", "NAMUR"))}, "imports": {}})
server.save("reglages.json", {"ma_position": "person.test"})
asked = []
def ha(path, body=None):
    asked.append(path)
    at = (datetime.datetime.now().astimezone() - datetime.timedelta(days=2)).isoformat()
    return json.dumps([[{"last_updated": at, "attributes": {"latitude": 50.47, "longitude": 4.87}}]])
server.ha = ha
server.city_center = lambda name: {"Namur": [50.466, 4.867], "Arlon": [49.68, 5.81]}[name]
server.locate()
points = server.read_json(os.path.join(server.folder(), "points.json"), {})["points"]
assert points == {"ok": [50.47, 4.87], "loin": None}, points
assert len(asked) == 2
server.save("reglages.json", {})
server.locate()
assert len(asked) == 2  # sans réglage, aucune lecture
print("OK position")
