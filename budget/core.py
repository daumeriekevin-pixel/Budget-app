"""Lecture des exports CSV (BNP Paribas Fortis, Revolut) et classement.

Les opérations sont gardées brutes. Le classement est refait à chaque affichage
à partir des réglages : changer un réglage reclasse tout l'historique.
"""
import calendar, csv, datetime, hashlib, html, io, re

# Les fichiers que l'on peut ajouter. « marine_ » désigne la ou le partenaire ; « _ep » une épargne.
ACCOUNTS = {"bnp": "BNP", "bnp_ep": "Épargne BNP", "revolut": "Revolut perso", "commun": "Compte commun",
            "marine_bnp": "BNP partenaire", "marine_bnp_ep": "Épargne BNP partenaire",
            "marine_revolut": "Revolut partenaire"}
# L'épargne Revolut est dans le même fichier que le compte : elle n'a qu'un solde.
BALANCES = list(ACCOUNTS) + ["revolut_ep", "commun_ep", "marine_revolut_ep"]
OTHER = "Particuliers et autres"


def num(s):
    return float((s or "0").replace(",", "."))


def iban(s):
    return re.sub(r"\s", "", s or "").upper()


def read(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    first = text.split("\n", 1)[0]
    delim = ";" if first.count(";") > first.count(",") else ","
    rows = list(csv.DictReader(io.StringIO(text), delimiter=delim))
    if not rows:
        raise ValueError("Le fichier est vide.")
    if "Date d'exécution" in rows[0]:
        return "bnp", rows
    if "Date de début" in rows[0] and "Produit" in rows[0]:
        joint = any(re.search("compte d.{0,8}pargne", r["Description"], re.I) for r in rows)
        return ("commun" if joint else "revolut"), rows
    raise ValueError("Ce fichier n'est pas un export BNP ou Revolut (format CSV).")


def where(t):
    """Jour, heure et ville du paiement par carte, d'après le texte du relevé (BNP les y écrit)."""
    out = {}
    m = re.search(r"NUMERO \d{4} \d\dXX XXXX \d{4} (.*?) (\d\d)/(\d\d)/(\d{4})(?: (\d\d:\d\d))?",
                  " ".join((t.get("detail") or "").split()))
    if m:
        shop, d, mo, y, hour = m.groups()
        out["jour"] = f"{y}-{mo}-{d}"
        if hour:
            out["heure"] = hour
        zipped = re.search(r"\b\d{4} (\D+)$", shop)
        name = " ".join((t.get("label") or "").split())
        city = zipped.group(1) if zipped else shop[len(name):] if name and shop.upper().startswith(name.upper() + " ") else ""
        if city.strip():
            out["lieu"] = city.strip().title()
    if t.get("heure"):
        out["heure"] = t["heure"]
    return out


def parse(data, slot=None):
    acc, rows = read(data)
    kind = acc
    if slot:
        if slot not in ACCOUNTS:
            raise ValueError("Compte inconnu.")
        wanted = "bnp" if "bnp" in slot else "commun" if slot == "commun" else "revolut"
        # Un Revolut sans « compte d'épargne » peut être perso ; un commun doit en avoir un.
        if kind != wanted:
            raise ValueError("Ce fichier ne correspond pas à ce compte : " + ACCOUNTS[slot] + ".")
        acc = slot
    out, seen = [], {}
    for r in rows:
        if kind == "bnp":
            if r["Statut"] != "Accepté":
                continue
            d, m, y = r["Date d'exécution"].split("/")
            t = {"date": f"{y}-{m}-{d}", "v": num(r["Montant"]), "iban": iban(r["Contrepartie"]),
                 "label": r["Nom de la contrepartie"] or r["Type de transaction"], "type": "", "savings": False,
                 "detail": (r.get("Détails") or "")[:300]}
            key = (r["Nº de séquence"], t["date"], r["Montant"])
        else:
            if r["État"] != "TERMINÉ":
                continue
            savings = r["Produit"] != "Valeur actuelle"
            if savings and not (kind == "commun" and r["Type"] == "Intérêts"):
                continue
            t = {"date": r["Date de début"][:10], "v": round(num(r["Montant"]) - num(r["Frais"]), 2), "iban": "",
                 "label": html.unescape(r["Description"]), "type": r["Type"], "savings": savings,
                 "heure": r["Date de début"][11:16]}
            key = (r["Date de début"], r["Montant"], t["label"], r["Solde"])
        base = "|".join((acc,) + key)
        seen[base] = seen.get(base, 0) + 1
        t["id"] = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()[:16]
        t["acc"] = acc
        t["label"] = t["label"][:80]
        out.append(t)
    return acc, out


def merge(known, new, days=5):
    """Ajoute les opérations nouvelles à « known » et renvoie leur nombre.

    La même opération peut arriver par un CSV et par la banque, avec un autre identifiant et à
    quelques jours près : elle est alors reliée à celle déjà connue au lieu d'être comptée deux fois."""
    def day(t):
        return datetime.date.fromisoformat(t["date"]).toordinal()
    links = {t["lien"] for t in known.values() if t.get("lien")}
    fresh = [t for t in new if t["id"] not in known and t["id"] not in links]
    here = {t["id"] for t in new}
    # Une opération déjà retrouvée sous son identifiant (ou son lien) ne peut pas servir deux fois.
    free = [t for t in known.values() if t["id"] not in here and not t.get("lien")]
    pairs = []
    for i, t in enumerate(fresh):
        for old in free:
            if old["acc"] != t["acc"] or old["v"] != t["v"] or old.get("savings"):
                continue
            gap = abs(day(old) - day(t))
            if old.get("src") != t.get("src"):
                if gap <= days:
                    pairs.append((gap, i, old["id"]))
            elif t.get("src") == "api" and not gap and old["label"] == t["label"]:
                pairs.append((gap, i, old["id"]))  # la banque a changé sa référence
    done, used = set(), set()
    for gap, i, old in sorted(pairs):
        if i not in done and old not in used:
            done.add(i)
            used.add(old)
            known[old]["lien"] = fresh[i]["id"]
    for i, t in enumerate(fresh):
        if i not in done:
            known[t["id"]] = t
    # Le relevé le plus complet apporte l'heure et le détail à l'opération déjà connue.
    linked = {t["lien"]: t for t in known.values() if t.get("lien")}
    for t in new:
        old = known.get(t["id"]) or linked.get(t["id"])
        if old is not None:
            for k in ("detail", "heure"):
                if t.get(k) and not old.get(k):
                    old[k] = t[k]
    return len(fresh) - len(done)


def has(words, text):
    for w in words:
        try:
            # IGNORECASE et non w.upper() : \b deviendrait \B.
            if re.search(w, text, re.IGNORECASE):
                return True
        except re.error:
            if w.upper() in text.upper():
                return True
    return False


def category(label, cfg, amount=None):
    for c in cfg["categories"]:
        # Bornes facultatives : la catégorie ne vaut que pour certains montants chez ce magasin.
        if amount is not None and (c.get("min") and amount < c["min"] or c.get("max") and amount > c["max"]):
            continue
        if has([w for w in c["mots"] if w.strip()], label):
            return c["nom"]
    return OTHER


TRANSFERS = {"perso": "Virement entre tes comptes", "commun": "Virement avec le compte commun",
             "epargne": "Épargne commune"}


def classify(t, cfg):
    """Renvoie (sens, catégorie), ou ("transfer", autre côté) pour un virement entre vos comptes.
    L'autre côté vaut "perso", "commun" ou "epargne" (l'épargne du compte commun)."""
    up, v, acc = t["label"].upper(), t["v"], t["acc"]
    mine = has([n for n in cfg["mes_noms"] if n.strip()], up)
    partner = (t["iban"] and t["iban"] in {iban(i) for i in cfg["partenaire_ibans"]}) \
        or has([n for n in cfg["partenaire_mots"] if n.strip()], up)
    own = t["iban"] and t["iban"] in {iban(i) for i in cfg["mes_ibans"]}
    name = cfg["partenaire_nom"] or "Partenaire"
    if t["savings"]:
        return "in", "Autres revenus"
    if acc == "bnp":
        if v > 0:
            if own:
                return "transfer", "commun" if mine and partner else "perso"
            if partner:
                return "in", name
            if has([n for n in cfg["employeur"] if n.strip()], up):
                return "in", "Salaire"
            if re.search("FINANCES|SPF", up):
                return "in", "Impôts"
            return "in", "Autres revenus"
        if mine:
            return "transfer", "commun" if partner else "perso"
        return "out", ("Versé à " + name) if partner else category(up, cfg, abs(v))
    if acc == "commun":
        # Un virement « toi & partenaire » est un mouvement entre le compte et son épargne.
        if "COMPTE D" in up or mine and partner:
            return "transfer", "epargne"
        if mine:
            return "transfer", "perso"
        if partner:
            return ("in", name) if v > 0 else ("out", "Versé à " + name)
        return "out", category(up, cfg, abs(v))
    if t["type"] in ("Paiement par carte", "Remboursement sur carte"):
        return "out", category(up, cfg, abs(v))
    if t["type"] == "REVX_TRANSFER" or "INVEST" in up:
        return "out", "Investissement"
    if t["type"] == "Ajout de fonds":
        return ("transfer", "perso") if mine else ("in", "Autres revenus")
    if mine or partner:
        return "transfer", "commun" if partner else "perso"
    cat = category(up, cfg, abs(v))
    return "out", cat


def paydays(items):
    """{"AAAA-MM": date du salaire}. Le salaire d'un mois est le dernier versement de
    l'employeur à partir du 20 ; tous ses autres versements sont des primes."""
    days = {}
    for t in items:
        if t["kind"] == "in" and t["cat"] == "Salaire" and t["date"][8:] >= "20":
            days[t["date"][:7]] = max(t["date"], days.get(t["date"][:7], ""))
    return days


def following(month):
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def budget_month(date, days):
    """Le mois du budget d'une date : à partir du jour de la paie, c'est le suivant."""
    cal = date[:7]
    return following(cal) if cal in days and date >= days[cal] else cal


def meals(account, items, today):
    """Titres-repas par mois : disponible et dépensé. None sans compte lu.
    Le mois commence à l'arrivée des titres (versés à partir du 20), comme pour la paie."""
    if "soldes" not in account:
        return None
    ops, days = account.get("tx", []), {}
    for op in ops:
        if op["montant"] > 0 and op["date"][8:] >= "20":
            days[op["date"][:7]] = max(op["date"], days.get(op["date"][:7], ""))
    solde, current = account["soldes"].get("LUNCH", 0), budget_month(today, paydays(items))
    keys = [budget_month(op["date"], days) for op in ops]
    months, available = {}, {}
    for key, op in zip(keys, ops):
        if op["montant"] < 0:
            months[key] = round(months.get(key, 0) - op["montant"], 2)
    for m in sorted(set(keys) | {current}):
        # Solde à la fin du mois, retrouvé à partir du solde actuel, plus ce qui y a été dépensé.
        end = solde - sum(op["montant"] for key, op in zip(keys, ops) if key > m)
        available[m] = round(end + months.get(m, 0), 2)
    return {"solde": solde, "courant": current, "mois": months, "dispo": available}


def balances(transactions, known):
    """Solde de chaque compte : le montant encodé à une date, plus les opérations qui suivent."""
    return {acc: {"montant": round(s["montant"] + sum(t["v"] for t in transactions
                  if t["acc"] == acc and not t["savings"] and t["date"] > s["date"]), 2), "date": s["date"]}
            for acc, s in known.items()}


def view(transactions, cfg):
    items = []
    for t in transactions:
        # Les épargnes ne servent qu'au solde ; les comptes du partenaire, qu'aux charges communes.
        if t["acc"] not in ("bnp", "revolut", "commun"):
            continue
        kind, cat = classify(t, cfg)
        if kind == "transfer":
            if not t["v"]:
                continue
            items.append({"id": t["id"], "acc": t["acc"], "date": t["date"], "label": t["label"],
                          "amount": round(abs(t["v"]), 2), "kind": "in" if t["v"] > 0 else "out",
                          "cat": TRANSFERS[cat], "int": cat})
            continue
        cat = cfg.get("une", {}).get(t["id"]) or cfg["corrections"].get(kind + "|" + t["label"].upper(), cat)
        amount = t["v"] if kind == "in" else -t["v"]
        if t["acc"] == "commun" and cat.startswith("Versé à "):
            amount = abs(t["v"])
        items.append({"id": t["id"], "acc": t["acc"], "date": t["date"], "label": t["label"],
                      "amount": round(amount, 2), "kind": kind, "cat": cat, **where(t)})
        if t["savings"]:  # sur l'épargne : ne change pas le solde du compte
            items[-1]["sav"] = True
    # Le mois du budget commence le jour de la paie : le salaire versé fin décembre ouvre janvier.
    days = paydays(items)
    for t in items:
        cal = t["date"][:7]
        if t["kind"] == "in" and t["cat"] == "Salaire" and t["date"] != days.get(cal):
            key = t["kind"] + "|" + t["label"].upper()
            if key not in cfg["corrections"]:
                t["cat"] = "Prime"
        t["month"] = following(cal) if cal in days and t["date"] >= days[cal] else cal
    for t in items:
        charge = t["kind"] == "out" and not t.get("int") and charge_of(t["label"], cfg)
        if charge:
            t["charge"] = charge["id"]
    return sorted(items, key=lambda x: x["date"], reverse=True)


def charge_of(label, cfg):
    """La charge fixe à laquelle correspond ce bénéficiaire, s'il y en a une."""
    for c in cfg.get("charges", []):
        if has([w for w in c["mots"] if w.strip()], label):
            return c
    return None


def shifted(month, n):
    total = int(month[:4]) * 12 + int(month[5:7]) - 1 + n
    return f"{total // 12}-{total % 12 + 1:02d}"


def due_date(charge, month):
    y, m = int(month[:4]), int(month[5:7])
    return datetime.date(y, m, min(charge["jour"], calendar.monthrange(y, m)[1]))


def occurrence(charge, date):
    """Le mois dont l'échéance est la plus proche : un prélèvement en retard le 1er
    reste celui du mois d'avant."""
    day = datetime.date.fromisoformat(date)
    months = [shifted(date[:7], n) for n in range(-12, 13)]
    if charge["mois"]:
        months = [m for m in months if int(m[5:]) == charge["mois"]]
    return min(months, key=lambda m: abs((due_date(charge, m) - day).days))


def check(items, cfg, month):
    """Compare les charges fixes d'un mois civil avec ce qui a été prélevé."""
    last = {}
    for t in items:
        last[t["acc"]] = max(t["date"], last.get(t["acc"], ""))
    out = []
    for c in cfg.get("charges", []):
        if month < c["depuis"] or c["mois"] and int(month[5:]) != c["mois"]:
            continue
        own = [t for t in items if t.get("charge") == c["id"]]
        hits = [t for t in own if occurrence(c, t["date"]) == month]
        paid = round(sum(t["amount"] for t in hits), 2)
        gap = round(paid - c["montant"], 2)
        acc = own[0]["acc"] if own else "bnp"
        if not hits:
            covered = last.get(acc, "") >= (due_date(c, month) + datetime.timedelta(days=5)).isoformat()
            state = "manque" if covered else "avenir"
        elif gap > c["seuil"]:
            state = "double" if len(hits) > 1 else "plus"
        elif -gap > c["seuil"]:
            state = "moins"
        else:
            state = "ok"
        key = f'{c["id"]}|{month}|{paid:.2f}'
        out.append({"cle": key, "vu": state in SIDES and key in cfg["vus"], "note": cfg.get("notes", {}).get(key, ""),
                    "id": c["id"], "nom": c["nom"], "mois": month, "jour": c["jour"], "attendu": c["montant"],
                    "paye": paid, "ecart": gap if hits else 0, "etat": state, "commun": c["commun"],
                    "dates": sorted(t["date"] for t in hits)})
    return out


SIDES = {"plus": "contre", "double": "contre", "moins": "pour", "manque": "attente"}


def alerts(items, cfg, today):
    """Les écarts du mois en cours et du précédent que personne n'a encore marqués « vu »."""
    out = []
    for month in (shifted(today[:7], -1), today[:7]):
        for line in check(items, cfg, month):
            if line["etat"] in SIDES and not line["vu"]:
                out.append({**line, "sens": SIDES[line["etat"]]})
    return out


def euros(v):
    return f"{v:.2f}".replace(".", ",") + " €"


def describe(a):
    month = f'{a["mois"][5:]}/{a["mois"][:4]}'
    if a["etat"] == "manque":
        return f'🟠 {a["nom"]} ({month}) : pas encore prélevé ({euros(a["attendu"])})'
    if a["etat"] == "moins":
        return f'🟢 {a["nom"]} ({month}) : {euros(-a["ecart"])} de moins, en ta faveur'
    twice = " en plusieurs fois" if a["etat"] == "double" else ""
    return f'🔴 {a["nom"]} ({month}) : {euros(a["ecart"])} de plus{twice}, en ta défaveur'


def partner_costs(transactions, cfg, items):
    """Les dépenses communes payées depuis les comptes du partenaire. Rien d'autre n'en sort."""
    days, out = paydays(items), []
    for t in transactions:
        if t["acc"] not in ("marine_bnp", "marine_revolut") or t["v"] >= 0 or t["savings"]:
            continue
        up = t["label"].upper()
        cat = cfg.get("une", {}).get(t["id"]) or cfg["corrections"].get("out|" + up, category(up, cfg, -t["v"]))
        charge = charge_of(t["label"], cfg)
        if not cfg["exceptions"].get(t["id"], charge["commun"] if charge else cat in cfg["communes"]):
            continue
        cal = t["date"][:7]
        out.append({**where(t), "acc": t["acc"], "id": t["id"], "date": t["date"], "label": t["label"], "amount": round(-t["v"], 2), "cat": cat,
                    "month": following(cal) if cal in days and t["date"] >= days[cal] else cal})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def savings_moves(items):
    """Argent mis de côté ou repris de l'épargne (la tienne et la commune), depuis les comptes courants.

    L'épargne commune est nommée par la banque. Chez BNP, un virement à ton nom est de l'épargne
    s'il n'arrive sur aucun autre de tes comptes suivis."""
    def day(t):
        return datetime.date.fromisoformat(t["date"]).toordinal()
    own = [t for t in items if t.get("int") == "perso"]
    pairs = sorted((abs(day(a) - day(b)), i, j) for i, a in enumerate(own) if a["acc"] == "bnp"
                   for j, b in enumerate(own) if b["acc"] != "bnp" and b["kind"] != a["kind"]
                   and b["amount"] == a["amount"] and abs(day(a) - day(b)) <= 5)
    used, matched = set(), set()
    for _, i, j in pairs:
        if i not in matched and j not in used:
            matched.add(i)
            used.add(j)
    found = [(t, "Épargne commune") for t in items if t.get("int") == "epargne"]
    found += [(t, "Épargne") for i, t in enumerate(own) if t["acc"] == "bnp" and i not in matched]
    return sorted(({"id": t["id"], "acc": t["acc"], "date": t["date"], "month": t["month"], "compte": name,
                    "sens": "mis" if t["kind"] == "out" else "repris", "amount": t["amount"]}
                   for t, name in found), key=lambda m: m["date"], reverse=True)


def history(items, months=36):
    """Résumé par mois pour la carte Home Assistant."""
    out = {}
    for t in items:
        if t.get("int"):
            continue
        m = out.setdefault(t["month"], {"e": 0, "s": 0, "c": {}})
        if t["kind"] == "in":
            m["e"] += t["amount"]
        else:
            m["s"] += t["amount"]
            m["c"][t["cat"]] = m["c"].get(t["cat"], 0) + t["amount"]
        if t["kind"] == "in" and t["cat"] == "Salaire":
            m["sal"] = round(m.get("sal", 0) + t["amount"], 2)
    for move in savings_moves(items):
        if move["month"] in out:
            ep = out[move["month"]].setdefault("ep", [0, 0])
            i = 0 if move["sens"] == "mis" else 1
            ep[i] = round(ep[i] + move["amount"], 2)
    for m in out.values():
        m["c"] = {k: round(v) for k, v in sorted(m["c"].items(), key=lambda a: -a[1])}
        m["e"], m["s"] = round(m["e"]), round(m["s"])
    return {k: out[k] for k in sorted(out)[-months:]}
