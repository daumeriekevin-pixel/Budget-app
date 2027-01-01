"""Lecture du solde et des opérations Pluxee (Belgique) sur users.pluxee.be.
Pluxee n'offre pas d'API : on lit ses pages. Bibliothèque standard uniquement."""
import datetime, html.parser, http.cookiejar, re, ssl, socket, subprocess, urllib.error, urllib.parse, urllib.request

HOST = "users.pluxee.be"
BASE = "https://" + HOST + "/fr"
PASSES = {"LUNCH": "Repas", "ECO": "Éco", "GIFT": "Cadeau", "CONSO": "Conso"}


class PluxeeError(ValueError):
    pass


class LoginError(PluxeeError):
    pass


def amount(text):
    s = re.sub(r"[^0-9,.\-]", "", text)
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        raise PluxeeError("Montant illisible sur la page Pluxee.")


class Page(html.parser.HTMLParser):
    """Relève les soldes (en-tête) et les lignes du tableau des opérations."""

    def __init__(self, text):
        super().__init__()
        self.soldes, self.rows, self.table = {}, [], False
        self._pass = self._price = self._row = self._cell = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a":
            self._pass = next((p for p in PASSES if p in (a.get("href") or "")), None)
        elif tag == "span" and self._pass and "balance--price" in cls:
            self._price = ""
        elif tag == "div" and "transactions-list--table" in cls:
            self.table = True
        elif tag == "tr":
            self._row = {}
        elif tag == "td" and self._row is not None:
            self._cell = next((c[len("views-field-"):] for c in cls if c.startswith("views-field-")), None)
            if self._cell:
                self._row[self._cell] = ""

    def handle_data(self, data):
        if self._price is not None:
            self._price += data
        elif self._cell:
            self._row[self._cell] += data

    def handle_endtag(self, tag):
        if tag == "span" and self._price is not None:
            self.soldes.setdefault(self._pass, amount(self._price))
            self._price = None
        elif tag == "a":
            self._pass = None
        elif tag == "td":
            self._cell = None
        elif tag == "tr" and self._row:
            if {"date", "description", "amount"} <= self._row.keys():
                self.rows.append({k: " ".join(v.split()) for k, v in self._row.items()})
            self._row = None


def operations(rows):
    out = []
    for r in rows:
        try:
            day = datetime.datetime.strptime(r["date"], "%d.%m.%Y").date().isoformat()
        except ValueError:
            raise PluxeeError("Date illisible sur la page Pluxee.")
        out.append({"date": day, "montant": amount(r["amount"]), "label": r["description"], "detail": r.get("detail", "")})
    return out


def context():
    """Vérification TLS normale. Le site n'envoie pas toujours le certificat intermédiaire :
    on va alors le chercher à l'adresse indiquée dans son certificat, la chaîne devant
    toujours remonter à une autorité reconnue par le système."""
    ctx = ssl.create_default_context()
    # Sans ceci, l'intermédiaire téléchargé serait lui-même considéré comme une autorité.
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    try:
        with socket.create_connection((HOST, 443), 20) as s, ctx.wrap_socket(s, server_hostname=HOST):
            return ctx
    except ssl.SSLCertVerificationError as e:
        if e.verify_code not in (20, 21):  # autre problème que la chaîne incomplète
            raise PluxeeError("Certificat du site Pluxee refusé.")
    peek = ssl._create_unverified_context()  # lit seulement le certificat, rien n'est envoyé
    with socket.create_connection((HOST, 443), 20) as s, peek.wrap_socket(s, server_hostname=HOST) as t:
        der = t.getpeercert(binary_form=True)
    text = subprocess.run(["openssl", "x509", "-inform", "DER", "-noout", "-text"],
                          input=der, capture_output=True, check=True).stdout.decode()
    m = re.search(r"CA Issuers - URI:(http://\S+)", text)
    if not m:
        raise PluxeeError("Certificat du site Pluxee incomplet.")
    with urllib.request.urlopen(m.group(1), timeout=20) as r:
        raw = r.read(100_000)
    ctx.load_verify_locations(cadata=raw.decode() if raw.startswith(b"-----") else raw)
    return ctx


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def login(user, password):
    """Ouvre une session ; renvoie la fonction qui lit une page."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context()),
                                         urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), _NoRedirect)
    form = urllib.parse.urlencode({"name": user, "pass": password, "form_build_id": "form_build_id",
                                   "form_id": "user_login_form", "op": "Se connecter"}).encode()
    try:
        with opener.open(BASE + "/user/login?destination=/fr/frontpage", form, timeout=30) as r:
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    if status == 302:
        raise LoginError("Pluxee refuse l'identifiant ou le mot de passe.")
    if status != 303:
        raise PluxeeError(f"Pluxee a répondu autre chose que prévu ({status}). "
                          "Le site a peut-être changé ou demande une vérification.")

    def get(path):
        with opener.open(BASE + path, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    return get


def read(user, password, pages=5):
    """Soldes par type de titre et dernières opérations des titres-repas."""
    try:
        get = login(user, password)
        soldes = Page(get("?check_logged_in=1")).soldes
        if not soldes:
            raise PluxeeError("Connecté, mais je ne trouve pas le solde sur la page.")
        ops = []
        for n in range(pages):
            page = Page(get(f"/mon-solde-sodexo-card?type=LUNCH&page={n}"))
            if not page.table and not n:
                raise PluxeeError("Solde lu, mais je ne trouve pas la liste des opérations.")
            ops += operations(page.rows)
            if len(page.rows) < 10:
                break
        return soldes, ops
    except urllib.error.HTTPError as e:
        raise PluxeeError(f"Pluxee a répondu par une erreur ({e.code}).")
    except OSError:
        raise PluxeeError("Impossible de joindre le site Pluxee.")
