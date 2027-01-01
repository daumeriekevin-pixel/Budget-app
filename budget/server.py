import datetime, json, math, os, re, secrets, subprocess, threading, time, urllib.parse, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import bank, core, pluxee

HERE = os.path.dirname(os.path.abspath(__file__))
OPTIONS = os.environ.get("OPTIONS_FILE", "/data/options.json")
SHARE = os.environ.get("SHARE_DIR", "/share")
PORT = int(os.environ.get("PORT", "8099"))
# Seul Home Assistant (ingress) peut se connecter : c'est lui qui vérifie l'identité.
INGRESS_IP = os.environ.get("INGRESS_IP", "172.30.32.2")
HA_API = os.environ.get("HA_API", "http://supervisor/core/api")
TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
LOCK = threading.RLock()
NETWORK = ("nfs", "nfs4", "cifs", "smb3")
MOUNTS = os.environ.get("MOUNTS_FILE", "/proc/mounts")


class Unavailable(Exception):
    pass


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def network_mounts():
    with open(MOUNTS, encoding="utf-8") as f:
        return {p[1] for p in (line.split() for line in f) if p[2] in NETWORK}


def folder():
    """Dossier des données. Refuse d'écrire si le NAS n'est pas monté."""
    opt = read_json(OPTIONS, {})
    name = os.path.basename(opt.get("dossier") or "budget")
    nas = opt.get("exiger_nas", True)
    msg = f"Le dossier du NAS « {name} » est inaccessible. Vérifie le NAS et le stockage réseau dans Home Assistant."
    try:
        # « Budget » et « budget » désignent le même stockage pour l'utilisateur. Un essai
        # de montage raté peut laisser un dossier vide portant l'autre casse.
        found = sorted((d for d in os.listdir(SHARE) if d.lower() == name.lower()), key=lambda d: d != name)
        if not nas:
            path = os.path.join(SHARE, found[0] if found else name)
            os.makedirs(path, exist_ok=True)
            return path
        for d in found:
            path = os.path.join(SHARE, d)
            try:
                os.listdir(path)  # déclenche le montage automatique
            except OSError:
                continue
            if path in network_mounts():
                return path
    except OSError:
        pass
    raise Unavailable(msg)


def settings():
    cfg = read_json(os.path.join(HERE, "defaults.json"), {})
    cfg.update(read_json(os.path.join(folder(), "reglages.json"), {}))
    return cfg


def database():
    return read_json(os.path.join(folder(), "budget.json"), {"tx": {}, "imports": {}})


def save(name, value):
    path = os.path.join(folder(), name)
    if os.path.exists(path):
        with open(path, "rb") as a, open(path + ".bak", "wb") as b:
            b.write(a.read())
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def check_settings(new):
    base = read_json(os.path.join(HERE, "defaults.json"), {})
    if not isinstance(new, dict):
        raise ValueError("Fichier de réglages non reconnu.")
    out = {}
    for key, default in base.items():
        value = new.get(key, default)
        number = type(default) is int and type(value) in (int, float)
        if not number and type(value) is not type(default):
            raise ValueError(f"Réglage incorrect : {key}")
        out[key] = value
    for acc, b in out["soldes"].items():
        if not (acc in core.BALANCES and isinstance(b, dict) and isinstance(b.get("montant"), (int, float))
                and isinstance(b.get("date"), str)):
            raise ValueError("Solde incorrect.")
    if out["theme"] not in ("ocean", "foret", "braise", "ambre", "aurore"):
        out["theme"] = base["theme"]
    if out["partage"] not in ("salaires", "moitie"):
        out["partage"] = base["partage"]
    for e in out["extras"]:
        if not (isinstance(e, dict) and isinstance(e.get("montant"), (int, float))
                and isinstance(e.get("mois"), str) and isinstance(e.get("label"), str)):
            raise ValueError("Dépense ajoutée incorrecte.")
    for c in out["charges"]:
        ok = (isinstance(c, dict) and str(c.get("nom", "")).strip() and isinstance(c.get("id"), str)
              and isinstance(c.get("montant"), (int, float)) and isinstance(c.get("seuil"), (int, float))
              and type(c.get("jour")) is int and 1 <= c["jour"] <= 31
              and type(c.get("mois")) is int and 0 <= c["mois"] <= 12
              and isinstance(c.get("mots"), list) and all(isinstance(w, str) for w in c["mots"])
              and isinstance(c.get("commun"), bool) and isinstance(c.get("depuis"), str))
        if not ok:
            raise ValueError("Chaque charge doit avoir un nom, un montant et un jour entre 1 et 31.")
    if not all(isinstance(v, str) for v in out["vus"]):
        raise ValueError("Réglage incorrect : vus")
    if not all(isinstance(v, str) for v in out["notes"].values()):
        raise ValueError("Réglage incorrect : notes")
    if not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in out["retraits"].values()):
        raise ValueError("Réglage incorrect : retraits")
    out["notifier"] = [n for n in out["notifier"] if isinstance(n, str) and re.fullmatch(r"mobile_app_[a-z0-9_]+", n)]
    for c in out["categories"]:
        if not (isinstance(c, dict) and str(c.get("nom", "")).strip() and isinstance(c.get("mots"), list)):
            raise ValueError("Chaque catégorie doit avoir un nom et une liste de mots.")
        if not all(isinstance(c.get(k, 0), (int, float)) for k in ("min", "max")):
            raise ValueError("Montant incorrect dans une catégorie.")
    for b in out["budgets"]:
        if not (isinstance(b, dict) and str(b.get("nom", "")).strip() and isinstance(b.get("cats"), list)
                and isinstance(b.get("montant"), (int, float))):
            raise ValueError("Budget incorrect.")
    return out


def add_file(raw, slot=None):
    acc, new = core.parse(raw, slot)
    with LOCK:
        db = database()
        added = core.merge(db["tx"], new)
        db["imports"][acc] = datetime.date.today().isoformat()
        save("budget.json", db)
    return {"account": core.ACCOUNTS[acc], "added": added, "known": len(new) - added}


def link():
    """État de la connexion aux banques (dans le dossier de données, jamais sur GitHub)."""
    return read_json(os.path.join(folder(), "banque.json"), {"banques": {}})


def bank_state():
    """Ce que l'écran a le droit de voir : ni jetons ni identifiants de session."""
    with LOCK:
        state, key = link(), bank.key_file(folder())
    return {"cle": bool(key), "dernier": state.get("dernier", ""), "erreur": state.get("erreur", ""),
            "attente": {k: state["attente"][k] for k in ("banque", "url")} if state.get("attente") else None,
            "banques": {name: {"fin": b["fin"], "comptes": [{"cle": a["cle"], "iban": a["iban"], "nom": a["nom"],
                        "slot": state.get("slots", {}).get(a["cle"], "")} for a in b["accounts"]]}
                        for name, b in state["banques"].items()}}


def need_key():
    key = bank.key_file(folder())
    if not key:
        raise ValueError("Je ne trouve pas le fichier .pem dans le dossier de données du NAS.")
    return key


# Les accès du partenaire sont rangés à part : sa banque ne remplace pas la tienne.
PARTNER = "|partenaire"


def bank_start(name, partner=False):
    url, state_id, until = bank.start(need_key(), name)
    with LOCK:
        state = link()
        state["attente"] = {"banque": name, "cle": name + (PARTNER if partner else ""), "state": state_id, "fin": until, "url": url}
        save("banque.json", state)
    return {"ok": True, "url": url}


def bank_code(address):
    code, state_id = bank.returned(address)
    wait = link().get("attente")
    if not wait or wait["state"] != state_id:
        raise ValueError("Cette adresse ne correspond pas à la dernière demande. Recommence la connexion.")
    session = bank.open_session(need_key(), code)
    with LOCK:
        state = link()
        cle = wait.get("cle", wait["banque"])
        state["banques"][cle] = {**session, "fin": wait["fin"]}
        slots = state.setdefault("slots", {})
        # Un seul compte chez BNP : c'est le compte courant. Ailleurs, l'utilisateur choisit.
        if wait["banque"].startswith("BNP") and len(session["accounts"]) == 1:
            slots.setdefault(session["accounts"][0]["cle"], "marine_bnp" if cle.endswith(PARTNER) else "bnp")
        state.pop("attente", None)
        state.pop("essai", None)
        save("banque.json", state)
    return {"ok": True}


def bank_slot(key, slot):
    if slot and slot not in core.BALANCES:
        raise ValueError("Compte inconnu.")
    with LOCK:
        state = link()
        for name, b in state.get("banques", {}).items():
            if slot and any(a["cle"] == key for a in b["accounts"]) \
                    and slot.startswith("marine_") != name.endswith(PARTNER):
                raise ValueError("Ce compte n'appartient pas à cette personne.")
        state.setdefault("slots", {})[key] = slot
        state.pop("essai", None)
        save("banque.json", state)
    return {"ok": True}


def sync():
    """Lit les opérations et les soldes des comptes choisis."""
    key = need_key()
    with LOCK:
        state, db = link(), database()
    today = datetime.date.today()
    got, sums, errors, seen, waiting = [], {}, [], [], {}
    for name, b in state["banques"].items():
        for a in b["accounts"]:
            slot = state.get("slots", {}).get(a["cle"])
            if not slot:
                continue
            try:
                if slot in core.ACCOUNTS:
                    last = state.get("lus", {}).get(slot)
                    # Les banques donnent environ trois mois ; ensuite on recouvre la dernière semaine.
                    since = (datetime.date.fromisoformat(last) - datetime.timedelta(days=10)) if last \
                        else today - datetime.timedelta(days=85)
                    pending = []
                    got.append((slot, bank.transactions(key, a["uid"], slot, since.isoformat(), pending)))
                    waiting[slot] = pending
                amount = bank.balance(key, a["uid"])
                if amount is not None:
                    sums[slot] = {"montant": amount, "date": today.isoformat()}
                seen.append(slot)
            except bank.BankError as e:
                errors.append(f"{core.ACCOUNTS.get(slot, slot)} : {e}")
    added = 0
    with LOCK:
        db = database()
        for slot, items in got:
            added += core.merge(db["tx"], items)
            db["imports"][slot] = today.isoformat()
        if got:
            save("budget.json", db)
        if sums:
            cfg = settings()
            cfg["soldes"] = {**cfg["soldes"], **sums}
            save("reglages.json", cfg)
        state = link()
        for slot in seen:
            state.setdefault("lus", {})[slot] = today.isoformat()
        if seen:
            state["dernier"] = datetime.datetime.now().isoformat(timespec="minutes")
        state["erreur"] = " — ".join(errors)
        state.setdefault("attente_tx", {}).update(waiting)
        save("banque.json", state)
    if not seen and not errors:
        raise ValueError("Choisis d'abord à quel compte de l'app correspond chaque compte de la banque.")
    return {"ok": True, "added": added, "erreur": state["erreur"]}


def daily():
    """Trois tentatives par jour (6 h, 12 h, 18 h) : les banques limitent les lectures à environ quatre."""
    now = datetime.datetime.now()
    try:
        with LOCK:
            state = link()
            if now.hour < 6 or state.get("essai") == f"{now.date()}-{now.hour // 6}" or not any(state.get("slots", {}).values()):
                return
            state["essai"] = f"{now.date()}-{now.hour // 6}"
            save("banque.json", state)
        if sync()["added"]:
            notify()
        remind(now.date())
    except (Unavailable, OSError, ValueError, KeyError) as e:
        print("Lecture des banques impossible :", e, flush=True)


def remind(today):
    """Prévient deux semaines avant la fin de l'accord d'une banque (une seule fois)."""
    with LOCK:
        state, cfg = link(), settings()
    for name, b in state["banques"].items():
        key = f"accord|{name}|{b['fin']}"
        if b["fin"] > (today + datetime.timedelta(days=14)).isoformat() or key in state.get("rappels", []):
            continue
        for phone in cfg["notifier"]:
            ha("/services/notify/" + phone, {"title": "Budget", "message":
               f"L'accord {name.replace(PARTNER, ' (partenaire)')} se termine le {b['fin'][8:]}/{b['fin'][5:7]} : reconnecte la banque dans l'app."})
        with LOCK:
            state = link()
            state.setdefault("rappels", []).append(key)
            save("banque.json", state)


def meals():
    """Compte Pluxee (identifiants compris), dans le dossier de données."""
    return read_json(os.path.join(folder(), "pluxee.json"), {})


def meals_save(state):
    # Pas de copie .bak : le fichier contient un mot de passe.
    path = os.path.join(folder(), "pluxee.json")
    with open(os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def meals_cipher(text, decrypt=False):
    """Chiffre le mot de passe (AES-256) avec une clé gardée sur le Raspberry, jamais sur le NAS."""
    key = os.path.join(os.path.dirname(OPTIONS), "pluxee.cle")
    with LOCK:
        if not os.path.exists(key):
            with open(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(secrets.token_hex(32))
    cmd = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-a", "-A", "-pass", "file:" + key]
    # Le texte passe par l'entrée standard : il n'apparaît pas dans la liste des processus.
    r = subprocess.run(cmd + (["-d"] if decrypt else []), input=text.encode(), capture_output=True)
    if r.returncode:
        raise ValueError("Mot de passe Pluxee illisible : saisis-le à nouveau.")
    return r.stdout.decode()


def meals_protect():
    """Chiffre un mot de passe enregistré en clair par une version précédente."""
    with LOCK:
        m = meals()
        if "mdp" in m:
            m["secret"] = meals_cipher(m.pop("mdp"))
            meals_save(m)


def meals_state():
    """Ce que l'écran a le droit de voir : jamais le mot de passe."""
    with LOCK:
        m = meals()
    return {"id": m.get("id", ""), "dernier": m.get("dernier", ""), "erreur": m.get("erreur", ""),
            "soldes": {pluxee.PASSES[k]: v for k, v in m.get("soldes", {}).items()}, "tx": m.get("tx", [])[:10]}


def meals_sync(user=None, password=None):
    """Lit Pluxee. Avec de nouveaux identifiants, ils ne sont gardés que s'ils fonctionnent."""
    m = meals()
    new = user is not None
    if not new:
        user = m.get("id")
        password = meals_cipher(m["secret"], decrypt=True) if m.get("secret") else None
    if not user or not password:
        raise ValueError("Indique ton identifiant et ton mot de passe Pluxee.")
    try:
        soldes, ops = pluxee.read(user, password)
    except pluxee.PluxeeError as e:
        if not new:
            with LOCK:
                m = meals()
                # Mot de passe refusé : plus d'essai automatique, pour ne pas bloquer le compte.
                m.update(erreur=str(e), bloque=isinstance(e, pluxee.LoginError))
                meals_save(m)
        raise
    with LOCK:
        # Pluxee ne montre que les dernières opérations : on garde les plus anciennes déjà lues.
        old, first = meals().get("tx", []), min((o["date"] for o in ops), default="")
        if meals().get("id") == user:
            ops = sorted(ops, key=lambda o: o["date"], reverse=True) + [o for o in old if o["date"] < first]
        meals_save({"id": user, "secret": meals_cipher(password), "soldes": soldes, "tx": ops,
                    "dernier": datetime.datetime.now().isoformat(timespec="minutes"),
                    "essai": datetime.date.today().isoformat()})
    return {"ok": True}


def meals_forget():
    with LOCK:
        meals_save({})
    return {"ok": True}


def meals_daily():
    now = datetime.datetime.now()
    try:
        meals_protect()
        with LOCK:
            m = meals()
            if now.hour < 6 or not m.get("secret") or m.get("bloque") or m.get("essai") == now.date().isoformat():
                return
            m["essai"] = now.date().isoformat()
            meals_save(m)
        meals_sync()
    except (Unavailable, OSError, ValueError, KeyError) as e:
        print("Lecture Pluxee impossible :", e, flush=True)


# Comptes personnels seulement : le point précis n'est jamais cherché pour le commun ni le partenaire.
OWN = ("bnp", "revolut")
GEO = os.environ.get("GEO_API", "https://nominatim.openstreetmap.org/search")


def city_center(name):
    """Centre d'une ville (OpenStreetMap). Seul le nom de la ville est envoyé."""
    query = urllib.parse.urlencode({"q": name, "format": "json", "limit": 1, "countrycodes": "be,fr,lu,nl,de"})
    req = urllib.request.Request(GEO + "?" + query, headers={"User-Agent": "budget-app (Home Assistant)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        found = json.load(r)
    time.sleep(1)  # limite demandée par le service
    return [float(found[0]["lat"]), float(found[0]["lon"])] if found else None


def distance(a, b):
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371 * math.hypot(x, math.radians(b[0] - a[0]))


def position(entity, when):
    """Dernière position connue par Home Assistant au moment donné."""
    start, end = when - datetime.timedelta(minutes=15), when + datetime.timedelta(minutes=5)
    query = urllib.parse.urlencode({"filter_entity_id": entity, "end_time": end.isoformat()})
    found = json.loads(ha("/history/period/" + urllib.parse.quote(start.isoformat()) + "?" + query))
    best = None
    for s in found[0] if found else []:
        a = s.get("attributes", {})
        if "latitude" not in a or "longitude" not in a:
            continue
        if best is None or datetime.datetime.fromisoformat(s["last_updated"]) <= when:
            best = [round(a["latitude"], 5), round(a["longitude"], 5)]
    return best


def locate():
    """Retient le point des paiements récents : l'historique de Home Assistant s'efface vite."""
    if not TOKEN:
        return
    try:
        with LOCK:
            cfg, db = settings(), database()
            store = read_json(os.path.join(folder(), "points.json"), {"points": {}, "villes": {}})
        entity, now = cfg["ma_position"], datetime.datetime.now().astimezone()
        if not entity.startswith("person."):
            return
        changed = False
        for t in db["tx"].values():
            if t["acc"] not in OWN or t["v"] >= 0 or t["id"] in store["points"]:
                continue
            w = core.where(t)
            if not (w.get("lieu") and w.get("heure")):
                continue
            when = datetime.datetime.fromisoformat(f"{w.get('jour', t['date'])}T{w['heure']}").astimezone()
            if not datetime.timedelta(0) <= now - when <= datetime.timedelta(days=10):
                continue
            here = position(entity, when)
            if not here:
                continue
            if w["lieu"] not in store["villes"]:
                store["villes"][w["lieu"]] = city_center(w["lieu"])
            center = store["villes"][w["lieu"]]
            if center is None:
                continue
            # Téléphone trop loin de la ville de la banque : pas de point plutôt qu'un faux.
            store["points"][t["id"]] = here if distance(here, center) <= 8 else None
            changed = True
        if changed:
            with LOCK:
                save("points.json", store)
    except (Unavailable, OSError, ValueError, KeyError, TypeError) as e:
        print("Position des paiements non lue :", e, flush=True)


def data():
    with LOCK:
        cfg, db = settings(), database()
    names = [c["nom"] for c in cfg["categories"]]
    partner = cfg["partenaire_nom"] or "Partenaire"
    items = core.view(db["tx"].values(), cfg)
    with LOCK:
        points = read_json(os.path.join(folder(), "points.json"), {}).get("points", {})
    for t in items:
        if t["acc"] in OWN and points.get(t["id"]):
            t["point"] = points[t["id"]]
    today = datetime.date.today().isoformat()
    first = min((t["date"][:7] for t in items), default=today[:7])
    months = [m for m in (core.shifted(today[:7], -n) for n in range(13)) if m >= first]
    checks = {m: lines for m in months if (lines := core.check(items, cfg, m))}
    with LOCK:
        repas = core.meals(meals(), items, today)
    with LOCK:
        pending = link().get("attente_tx", {})
    waiting = [{**core.where(t), "acc": t["acc"], "date": t["date"], "label": t["label"], "amount": round(-t["v"], 2)}
               for slot in ("bnp", "revolut", "commun") for t in pending.get(slot, []) if t["v"] < 0]
    return {"attente": waiting, "repas": repas, "checks": checks, "alertes": core.alerts(items, cfg, today),
            "hers": core.partner_costs(db["tx"].values(), cfg, items), "epargne": core.savings_moves(items), "tx": items, "imports": db["imports"], "settings": cfg,
            "soldes": core.balances(list(db["tx"].values()), cfg["soldes"]),
            "cats": {"in": ["Salaire", "Prime", partner, "Impôts", "Autres revenus"],
                     "out": names + ["Investissement", "Versé à " + partner, core.OTHER]}}


def ha(path, body=None):
    req = urllib.request.Request(HA_API + path, None if body is None else json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def phones():
    """Les téléphones qui peuvent recevoir une notification."""
    if not TOKEN:
        return []
    try:
        domains = json.loads(ha("/services"))
        return sorted(n for d in domains if d["domain"] == "notify" for n in d["services"] if n.startswith("mobile_app_"))
    except (OSError, ValueError, KeyError, TypeError):
        return []


def notify():
    """Après un import : prévient les téléphones choisis des écarts pas encore signalés."""
    if not TOKEN:
        return
    try:
        with LOCK:
            d = data()
            sent = read_json(os.path.join(folder(), "alertes.json"), [])
        new = [a for a in d["alertes"] if a["cle"] not in sent]
        if not new or not d["settings"]["notifier"]:
            return
        message = "\n".join(core.describe(a) for a in new)
        done = False
        for phone in d["settings"]["notifier"]:
            try:
                ha("/services/notify/" + phone, {"title": "Budget : à vérifier", "message": message})
                done = True
            except OSError as e:
                print("Notification non envoyée :", e, flush=True)
        if done:
            with LOCK:
                save("alertes.json", sent + [a["cle"] for a in new])
    except (Unavailable, OSError, ValueError) as e:
        print("Notification non envoyée :", e, flush=True)


def push():
    """Envoie le résumé à Home Assistant (capteur en lecture seule)."""
    if not TOKEN:
        return
    try:
        d = data()
        months = core.history(d["tx"])
    except (Unavailable, OSError, ValueError) as e:
        print("Capteur non mis à jour :", e, flush=True)
        return
    if not months:
        return
    last = [m for m in months if months[m]["s"]] or list(months)
    m = months[last[-1]]
    body = {"state": m["e"] - m["s"], "attributes": {
        "friendly_name": "Budget reste du mois", "unit_of_measurement": "€",
        "icon": "mdi:piggy-bank", "dernier_mois": last[-1], "historique": months, "theme": d["settings"]["theme"],
        "budgets": [b for b in d["settings"]["budgets"] if b["montant"]], "repas": d["repas"],
        "alertes": [{"sens": a["sens"], "texte": core.describe(a)} for a in d["alertes"]]}}
    req = urllib.request.Request(HA_API + "/states/sensor.budget_reste", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except OSError as e:
        print("Capteur non mis à jour :", e, flush=True)


def push_loop():
    while True:
        daily()
        meals_daily()
        locate()
        push()
        time.sleep(600)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        if self.client_address[0] == INGRESS_IP:
            return True
        self.send(403, {"error": "Ouvrir depuis Home Assistant."})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        if self.path == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html")
        if self.path != "/api/data":
            return self.send(404, {"error": "introuvable"})
        try:
            self.send(200, {**data(), "phones": phones(), "banque": bank_state(), "pluxee": meals_state()})
        except Unavailable as e:
            self.send(503, {"error": str(e)})
        except (OSError, ValueError):
            self.send(500, {"error": "Fichier de données illisible (voir budget.json.bak sur le NAS)."})

    def do_POST(self):
        if not self.allowed():
            return
        if self.headers.get("X-Budget") != "1":  # refuse les requêtes d'un autre site
            return self.send(403, {"error": "refusé"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000:
            return self.send(413, {"error": "Fichier trop grand."})
        body = self.rfile.read(n)
        try:
            if self.path.split("?")[0] == "/api/import":
                url = urllib.parse.urlsplit(self.path)
                result = add_file(body, urllib.parse.parse_qs(url.query).get("compte", [None])[0])
            elif self.path == "/api/settings":
                with LOCK:
                    save("reglages.json", check_settings({**settings(), **json.loads(body)}))  # envoi partiel : le reste est gardé
                result = {"ok": True}
            elif self.path == "/api/rule":
                r = json.loads(body)
                with LOCK:
                    cfg = settings()
                    up = r["label"].upper()
                    # Magasin dont la catégorie dépend du montant : on ne déplace que cette opération.
                    ranged = any((c.get("min") or c.get("max")) and core.has([w for w in c["mots"] if w.strip()], up)
                                 for c in cfg["categories"])
                    if ranged and r.get("id"):
                        cfg["une"][str(r["id"])] = str(r["cat"])
                    else:
                        cfg["corrections"][r["kind"] + "|" + up] = str(r["cat"])
                    save("reglages.json", cfg)
                result = {"ok": True}
            elif self.path == "/api/pluxee/connect":
                r = json.loads(body)
                result = meals_sync(str(r["id"]).strip(), str(r["mdp"]))
            elif self.path == "/api/pluxee/sync":
                result = meals_sync()
            elif self.path == "/api/pluxee/oublier":
                result = meals_forget()
            elif self.path == "/api/bank/connect":
                r = json.loads(body)
                result = bank_start(r["banque"], r.get("qui") == "partenaire")
            elif self.path == "/api/bank/code":
                result = bank_code(str(json.loads(body)["url"]))
            elif self.path == "/api/bank/slot":
                r = json.loads(body)
                result = bank_slot(str(r["cle"]), str(r["slot"]))
            elif self.path == "/api/bank/sync":
                result = sync()
            else:
                return self.send(404, {"error": "introuvable"})
        except Unavailable as e:
            return self.send(503, {"error": str(e)})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception:
            return self.send(400, {"error": "Fichier non reconnu."})
        if self.path.startswith("/api/import") or self.path == "/api/bank/sync":
            locate()
        push()
        if self.path.startswith("/api/import") or self.path == "/api/bank/sync":
            notify()
        self.send(200, result)


if __name__ == "__main__":
    threading.Thread(target=push_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
