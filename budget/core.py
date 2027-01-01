"""Lecture des exports CSV (BNP Paribas Fortis, Revolut) et classement.

Les opérations sont gardées brutes. Le classement est refait à chaque affichage
à partir des réglages : changer un réglage reclasse tout l'historique.
"""
import csv, hashlib, html, io, re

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
                 "label": r["Nom de la contrepartie"] or r["Type de transaction"], "type": "", "savings": False}
            key = (r["Nº de séquence"], t["date"], r["Montant"])
        else:
            if r["État"] != "TERMINÉ":
                continue
            savings = r["Produit"] != "Valeur actuelle"
            if savings and not (kind == "commun" and r["Type"] == "Intérêts"):
                continue
            t = {"date": r["Date de début"][:10], "v": round(num(r["Montant"]) - num(r["Frais"]), 2), "iban": "",
                 "label": html.unescape(r["Description"]), "type": r["Type"], "savings": savings}
            key = (r["Date de début"], r["Montant"], t["label"], r["Solde"])
        base = "|".join((acc,) + key)
        seen[base] = seen.get(base, 0) + 1
        t["id"] = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()[:16]
        t["acc"] = acc
        t["label"] = t["label"][:80]
        out.append(t)
    return acc, out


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


def category(label, cfg):
    for c in cfg["categories"]:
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
        return "out", ("Versé à " + name) if partner else category(up, cfg)
    if acc == "commun":
        # Un virement « toi & partenaire » est un mouvement entre le compte et son épargne.
        if "COMPTE D" in up or mine and partner:
            return "transfer", "epargne"
        if mine:
            return "transfer", "perso"
        if partner:
            return ("in", name) if v > 0 else ("out", "Versé à " + name)
        return "out", category(up, cfg)
    if t["type"] in ("Paiement par carte", "Remboursement sur carte"):
        return "out", category(up, cfg)
    if t["type"] == "REVX_TRANSFER" or "INVEST" in up:
        return "out", "Investissement"
    if t["type"] == "Ajout de fonds":
        return ("transfer", "perso") if mine else ("in", "Autres revenus")
    if mine or partner:
        return "transfer", "commun" if partner else "perso"
    cat = category(up, cfg)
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
        cat = cfg["corrections"].get(kind + "|" + t["label"].upper(), cat)
        amount = t["v"] if kind == "in" else -t["v"]
        if t["acc"] == "commun" and cat.startswith("Versé à "):
            amount = abs(t["v"])
        items.append({"id": t["id"], "acc": t["acc"], "date": t["date"], "label": t["label"],
                      "amount": round(amount, 2), "kind": kind, "cat": cat})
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
    return sorted(items, key=lambda x: x["date"], reverse=True)


def partner_costs(transactions, cfg, items):
    """Les dépenses communes payées depuis les comptes du partenaire. Rien d'autre n'en sort."""
    days, out = paydays(items), []
    for t in transactions:
        if t["acc"] not in ("marine_bnp", "marine_revolut") or t["v"] >= 0 or t["savings"]:
            continue
        up = t["label"].upper()
        cat = cfg["corrections"].get("out|" + up, category(up, cfg))
        if not cfg["exceptions"].get(t["id"], cat in cfg["communes"]):
            continue
        cal = t["date"][:7]
        out.append({"id": t["id"], "date": t["date"], "label": t["label"], "amount": round(-t["v"], 2), "cat": cat,
                    "month": following(cal) if cal in days and t["date"] >= days[cal] else cal})
    return sorted(out, key=lambda x: x["date"], reverse=True)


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
    for m in out.values():
        m["c"] = {k: round(v) for k, v in sorted(m["c"].items(), key=lambda a: -a[1])}
        m["e"], m["s"] = round(m["e"]), round(m["s"])
    return {k: out[k] for k in sorted(out)[-months:]}
