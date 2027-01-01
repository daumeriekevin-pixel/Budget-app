"""Connexion aux banques par Enable Banking (lecture seule).

La clé privée (fichier <identifiant de l'application>.pem) reste dans le dossier de données :
elle ne sert qu'à signer les demandes et n'est jamais envoyée.
"""
import base64, datetime, hashlib, html, json, os, re, secrets, subprocess, time, urllib.error, urllib.parse, urllib.request

API = os.environ.get("BANK_API", "https://api.enablebanking.com")
REDIRECT = os.environ.get("BANK_REDIRECT", "https://localhost/retour")
COUNTRY = os.environ.get("BANK_COUNTRY", "BE")
BANKS = ("BNP Paribas Fortis", "Revolut")
KEY = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.pem", re.I)


class BankError(ValueError):
    pass


def key_file(folder):
    found = sorted(f for f in os.listdir(folder) if KEY.fullmatch(f))
    return os.path.join(folder, found[-1]) if found else None


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def token(path, now=None):
    now = int(now or time.time())
    head = {"typ": "JWT", "alg": "RS256", "kid": os.path.basename(path)[:-4]}
    body = {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600}
    signed = b".".join(b64(json.dumps(x).encode()) for x in (head, body))
    run = subprocess.run(["openssl", "dgst", "-sha256", "-sign", path], input=signed, capture_output=True)
    if run.returncode:
        raise BankError("La clé .pem est illisible. Recopie le fichier téléchargé, sans le modifier.")
    return (signed + b"." + b64(run.stdout)).decode()


def call(path_to_key, path, body=None):
    req = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + token(path_to_key), "Content-Type": "application/json",
                                  "Accept": "application/json", "User-Agent": "budget-app"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            info = json.load(e)
            detail = " ".join(str(info[k]) for k in ("error", "message") if info.get(k))
        except (ValueError, AttributeError):
            detail = ""
        raise BankError(f"La banque a refusé la demande ({e.code}) {detail}".strip()[:300])
    except (OSError, ValueError):
        raise BankError("Enable Banking ne répond pas. Réessaie plus tard.")


def start(key, bank, days=180):
    """Renvoie l'adresse de la banque où donner son accord, et le jeton « state » à retrouver au retour."""
    if bank not in BANKS:
        raise BankError("Banque inconnue.")
    found = [a for a in call(key, "/aspsps?country=" + COUNTRY).get("aspsps", []) if a.get("name") == bank]
    if found and found[0].get("maximum_consent_validity"):
        days = min(days, found[0]["maximum_consent_validity"] // 86400)
    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days) - datetime.timedelta(hours=1)
    state = secrets.token_urlsafe(16)
    answer = call(key, "/auth", {"access": {"valid_until": until.isoformat(timespec="seconds"),
                                            "balances": True, "transactions": True},
                                 "aspsp": {"name": bank, "country": COUNTRY}, "state": state,
                                 "redirect_url": REDIRECT, "psu_type": "personal"})
    return answer["url"], state, until.date().isoformat()


def returned(address):
    """Le code et le « state » contenus dans l'adresse de retour collée par l'utilisateur."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(address.strip()).query)
    if "error" in query:
        raise BankError("La banque n'a pas donné l'accord : " + query.get("error_description", query["error"])[0][:200])
    if "code" not in query or "state" not in query:
        raise BankError("Adresse incomplète : copie toute l'adresse de la page affichée après la banque.")
    return query["code"][0], query["state"][0]


def open_session(key, code):
    answer = call(key, "/sessions", {"code": code})
    accounts = [{"uid": a["uid"], "iban": (a.get("account_id") or {}).get("iban") or "",
                 "nom": " · ".join(str(a[k]) for k in ("name", "product", "cash_account_type", "currency") if a.get(k)),
                 "cle": a.get("identification_hash") or a["uid"]}
                for a in answer.get("accounts", []) if a.get("uid")]
    return {"session_id": answer["session_id"], "accounts": accounts}


def label(raw, debit):
    party = (raw.get("creditor") if debit else raw.get("debtor")) or {}
    text = party.get("name") or " ".join(raw.get("remittance_information") or []) \
        or (raw.get("bank_transaction_code") or {}).get("description") or "Opération"
    return " ".join(html.unescape(text).split())[:80]


def transaction(raw, acc, status="BOOK"):
    """Une opération de la banque dans le même format que les lignes d'un CSV."""
    if raw.get("status", "BOOK") != status:
        return None
    debit = raw.get("credit_debit_indicator") == "DBIT"
    amount = round(abs(float(raw["transaction_amount"]["amount"])), 2)
    dates = [raw.get(k) for k in ("transaction_date", "booking_date", "value_date")]
    date = next((d for d in dates if d), None)
    if status == "PDNG":
        date = date or datetime.date.today().isoformat()
    if not date or raw["transaction_amount"].get("currency", "EUR") != "EUR":
        return None
    other = (raw.get("creditor_account") if debit else raw.get("debtor_account")) or {}
    t = {"date": date[:10], "v": -amount if debit else amount, "iban": re.sub(r"\s", "", other.get("iban") or "").upper(),
         "label": label(raw, debit), "type": "", "savings": False, "acc": acc, "src": "api",
         "detail": " ".join(raw.get("remittance_information") or [])[:300]}
    t["ref"] = raw.get("entry_reference") or raw.get("transaction_id") or ""
    return t


def identify(items):
    seen = {}
    for t in items:
        ref = t.pop("ref", "")
        base = "|".join(("api", t["acc"], ref)) if ref else "|".join(("api", t["acc"], t["date"], str(t["v"]), t["label"]))
        seen[base] = seen.get(base, 0) + 1
        t["id"] = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()[:16]
    return items


def transactions(key, uid, acc, since, pending=None):
    out, more = [], None
    for _ in range(40):
        query = {"date_from": since}
        if more:
            query["continuation_key"] = more
        answer = call(key, f"/accounts/{urllib.parse.quote(uid)}/transactions?" + urllib.parse.urlencode(query))
        out += [t for raw in answer.get("transactions", []) if (t := transaction(raw, acc))]
        if pending is not None:  # paiements pas encore comptabilisés : montrés, jamais additionnés
            pending += [t for raw in answer.get("transactions", []) if (t := transaction(raw, acc, "PDNG"))]
        more = answer.get("continuation_key")
        if not more:
            break
    return identify(out)


def balance(key, uid):
    found = call(key, f"/accounts/{urllib.parse.quote(uid)}/balances").get("balances", [])
    order = ("ITBD", "CLBD", "XPCD", "ITAV", "CLAV")
    for b in sorted(found, key=lambda b: order.index(b.get("balance_type")) if b.get("balance_type") in order else 9):
        return round(float(b["balance_amount"]["amount"]), 2)
    return None
