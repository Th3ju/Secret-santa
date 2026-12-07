"""Secret Santa auto-hébergé. Python standard uniquement, aucune dépendance."""
import base64
import hmac
import json
import os
import random
import secrets
import sys
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote

PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
BASE_URL = os.environ.get("BASE_URL", "").rstrip("/")
DATA_FILE = os.path.join(os.environ.get("DATA_DIR", "data"), "santa.json")
PORT = int(os.environ.get("PORT", "8000"))
CSRF = secrets.token_urlsafe(24)
LOCK = threading.Lock()


# ---------- Données ----------

def load():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        # people: {token: {name, seen}}, exclusions: [[donneur, receveur]]
        return {"title": "Secret Santa", "info": "", "people": {},
                "exclusions": [], "draw": {}}


def save(data):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA_FILE)


# ---------- Tirage ----------

def make_draw(ids, exclusions):
    """Renvoie {donneur: receveur}, ou None si aucun tirage n'est possible."""
    rng = random.SystemRandom()
    banned = {tuple(pair) for pair in exclusions}
    allowed = {g: [r for r in ids if r != g and (g, r) not in banned] for g in ids}

    # 1) Mélanges au hasard : tous les tirages valides ont la même probabilité.
    receivers = list(ids)
    for _ in range(20000):
        rng.shuffle(receivers)
        if all(r in allowed[g] for g, r in zip(ids, receivers)):
            return dict(zip(ids, receivers))

    # 2) Exclusions très contraignantes : couplage, qui trouve une solution
    #    s'il en existe une.
    giver_of = {}

    def assign(giver, visited):
        options = list(allowed[giver])
        rng.shuffle(options)
        for r in options:
            if r in visited:
                continue
            visited.add(r)
            if r not in giver_of or assign(giver_of[r], visited):
                giver_of[r] = giver
                return True
        return False

    order = list(ids)
    rng.shuffle(order)
    if not all(assign(g, set()) for g in order):
        return None
    return {g: r for r, g in giver_of.items()}


# ---------- Actions de l'organisateur ----------

def act(data, action, form):
    """Modifie data. Renvoie un message à afficher."""
    people, drawn = data["people"], bool(data["draw"])
    get = lambda key: form.get(key, [""])[0].strip()

    if action == "settings":
        data["title"] = get("title")[:100] or "Secret Santa"
        data["info"] = get("info")[:500]
        return "Réglages enregistrés."
    if action == "reset":
        data["draw"] = {}
        for p in people.values():
            p["seen"] = False
        return "Tirage annulé. Les liens restent les mêmes."
    if drawn:
        return "Annulez d'abord le tirage pour modifier la liste."

    if action == "add":
        known = {p["name"].casefold() for p in people.values()}
        added = skipped = 0
        for line in get("names").splitlines():
            name = " ".join(line.split())[:60]
            if not name:
                continue
            if name.casefold() in known:
                skipped += 1
                continue
            known.add(name.casefold())
            people[secrets.token_urlsafe(16)] = {"name": name, "seen": False}
            added += 1
        note = f" {skipped} doublon(s) ignoré(s)." if skipped else ""
        return f"{added} participant(s) ajouté(s).{note}"
    if action == "remove":
        token = get("id")
        people.pop(token, None)
        data["exclusions"] = [e for e in data["exclusions"] if token not in e]
        return "Participant retiré."
    if action == "exclude":
        a, b = get("giver"), get("receiver")
        if a not in people or b not in people or a == b:
            return "Choisissez deux personnes différentes."
        pairs = [[a, b]] + ([[b, a]] if get("both") else [])
        for pair in pairs:
            if pair not in data["exclusions"]:
                data["exclusions"].append(pair)
        return "Exclusion ajoutée."
    if action == "unexclude":
        pair = [get("giver"), get("receiver")]
        data["exclusions"] = [e for e in data["exclusions"] if e != pair]
        return "Exclusion supprimée."
    if action == "draw":
        if len(people) < 3:
            return "Il faut au moins 3 participants."
        result = make_draw(list(people), data["exclusions"])
        if result is None:
            return "Tirage impossible avec ces exclusions. Retirez-en une."
        data["draw"] = result
        return "Tirage effectué. Vous pouvez envoyer les liens."
    return "Action inconnue."


# ---------- Pages ----------

STYLE = """
body{font-family:system-ui,sans-serif;background:#f6f3ee;color:#222;margin:0;padding:16px}
main{max-width:640px;margin:auto}
section{background:#fff;border-radius:12px;padding:16px;margin:16px 0}
h1{color:#a4161a}h2{font-size:1.1rem;margin-top:0}
input,select,textarea,button{font:inherit;padding:8px;border:1px solid #bbb;border-radius:8px;box-sizing:border-box}
textarea,input[type=text]{width:100%}
button{background:#1b5e3a;color:#fff;border:0;cursor:pointer}
button.light{background:#eee;color:#222}
.row{display:flex;gap:8px;align-items:center;margin:8px 0;flex-wrap:wrap}
.grow{flex:1;min-width:140px}
.msg{background:#fff3cd;padding:12px;border-radius:8px}
.big{font-size:2.2rem;font-weight:700;color:#a4161a;text-align:center}
.center{text-align:center}small{color:#666}
"""

SCRIPT = """
function copyLink(btn){
  var field = btn.parentNode.querySelector('input');
  var done = function(){ btn.textContent = 'Copié'; };
  var fallback = function(){  // HTTP sur le réseau local, ou accès refusé
    field.select();
    if (document.execCommand('copy')) done();
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(field.value).then(done, fallback);
  } else {
    fallback();
  }
}
"""


def page(title, body):
    return (f'<!doctype html><html lang="fr"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style>'
            f'<main>{body}</main><script>{SCRIPT}</script></html>')


def form(action, inner, confirm=""):
    onsubmit = f' onsubmit="return confirm(\'{confirm}\')"' if confirm else ""
    return (f'<form method="post" action="/admin/{action}"{onsubmit}>'
            f'<input type="hidden" name="csrf" value="{CSRF}">{inner}</form>')


def hidden(**fields):
    return "".join(f'<input type="hidden" name="{k}" value="{escape(v)}">'
                   for k, v in fields.items())


def admin_page(data, base, message):
    people, drawn = data["people"], bool(data["draw"])
    out = [f"<h1>🎅 {escape(data['title'])}</h1>"]
    if message:
        out.append(f'<p class="msg">{escape(message)}</p>')

    out.append("<section><h2>Réglages</h2>" + form("settings",
        f'<p><input type="text" name="title" value="{escape(data["title"])}"></p>'
        f'<p><textarea name="info" rows="2" placeholder="Message pour tous : budget, date…">'
        f'{escape(data["info"])}</textarea></p><button>Enregistrer</button>') + "</section>")

    if drawn and ("//localhost" in base or "//127." in base):
        out.append('<p class="msg">Ces liens ne marcheront que sur cet ordinateur. '
                   'Renseignez BASE_URL (voir le README).</p>')

    out.append(f"<section><h2>Participants ({len(people)})</h2>")
    for token, p in people.items():
        name = escape(p["name"])
        if drawn:
            link = f"{base}/p/{token}"
            status = "✅ vu" if p["seen"] else "⏳ pas encore vu"
            out.append(f'<div><b>{name}</b> <small>{status}</small><div class="row">'
                       f'<input class="grow" readonly value="{escape(link)}">'
                       f'<button type="button" onclick="copyLink(this)">Copier</button></div></div>')
        else:
            out.append(form("remove", f'<div class="row"><span class="grow">{name}</span>'
                            f'{hidden(id=token)}<button class="light">Retirer</button></div>'))
    if not drawn:
        out.append(form("add", '<p><textarea name="names" rows="4" '
                        'placeholder="Un prénom par ligne"></textarea></p><button>Ajouter</button>'))
    out.append("</section>")

    out.append("<section><h2>Exclusions</h2>")
    for a, b in data["exclusions"]:
        label = f'{escape(people[a]["name"])} n\'offre pas à {escape(people[b]["name"])}'
        if drawn:
            out.append(f"<p>{label}</p>")
        else:
            out.append(form("unexclude", f'<div class="row"><span class="grow">{label}</span>'
                            f'{hidden(giver=a, receiver=b)}<button class="light">Supprimer</button></div>'))
    if not drawn:
        options = "".join(f'<option value="{t}">{escape(p["name"])}</option>'
                          for t, p in people.items())
        out.append(form("exclude",
            f'<div class="row"><select class="grow" name="giver">{options}</select>'
            f'<span>n\'offre pas à</span>'
            f'<select class="grow" name="receiver">{options}</select></div>'
            f'<div class="row"><label class="grow"><input type="checkbox" name="both" value="1" checked> '
            f'dans les deux sens (couple…)</label><button>Exclure</button></div>'))
    out.append("</section><section><h2>Tirage</h2>")
    if drawn:
        out.append("<p>Envoyez à chacun <b>son</b> lien, sans l'ouvrir vous-même.</p>")
        out.append(form("reset", '<button class="light">Annuler le tirage</button>',
                        confirm="Annuler le tirage ? Les résultats déjà vus ne seront plus valables."))
    else:
        out.append(form("draw", "<button>Lancer le tirage</button>"))
    out.append("</section>")
    return page(data["title"], "".join(out))


def person_page(data, token, reveal):
    me = data["people"][token]
    body = [f'<h1 class="center">🎄 {escape(data["title"])}</h1>',
            f'<section class="center"><p>Bonjour <b>{escape(me["name"])}</b> !</p>']
    if not data["draw"]:
        body.append("<p>Le tirage n'a pas encore eu lieu. Revenez plus tard.</p>")
    elif reveal:
        target = data["people"][data["draw"][token]]["name"]
        body.append(f'<p>Vous offrez un cadeau à</p><p class="big">{escape(target)}</p>'
                    f'<p>Chut, c\'est un secret 🤫</p>')
    else:
        # Un bouton évite que l'aperçu de lien d'une messagerie révèle le nom.
        body.append(f'<form method="post" action="/p/{quote(token)}">'
                    f'<button>Découvrir à qui j\'offre</button></form>')
    if data["info"]:
        body.append(f"<p><small>{escape(data['info'])}</small></p>")
    body.append("</section>")
    return page(data["title"], "".join(body))


# ---------- Serveur ----------

class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *args):
        pass  # les liens privés ne doivent pas finir dans les logs

    def send(self, status, body="", headers=()):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("X-Frame-Options", "DENY")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def is_admin(self):
        kind, _, value = self.headers.get("Authorization", "").partition(" ")
        if kind.lower() == "basic":
            try:
                password = base64.b64decode(value).decode("utf-8").partition(":")[2]
            except ValueError:
                password = ""
            if hmac.compare_digest(password.encode(), PASSWORD.encode()):
                return True
            time.sleep(1)  # freine les essais de mots de passe
        self.send(401, "Mot de passe requis.",
                  [("WWW-Authenticate", 'Basic realm="Secret Santa", charset="UTF-8"')])
        return False

    def read_form(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return {}
        if not 0 < length <= 20000:
            return {}
        return parse_qs(self.rfile.read(length).decode("utf-8", "replace"))

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/":
            return self.send(303, headers=[("Location", "/admin")])
        if path == "/admin":
            if not self.is_admin():
                return
            base = BASE_URL or "http://" + self.headers.get("Host", f"localhost:{PORT}")
            message = parse_qs(query).get("m", [""])[0]
            with LOCK:
                return self.send(200, admin_page(load(), base, message))
        if path.startswith("/p/"):
            with LOCK:
                data = load()
            if path[3:] in data["people"]:
                return self.send(200, person_page(data, path[3:], reveal=False))
        self.send(404, page("Introuvable", "<p>Lien introuvable.</p>"))

    def do_POST(self):
        path = self.path.partition("?")[0]
        if path.startswith("/p/"):
            token = path[3:]
            with LOCK:
                data = load()
                if token in data["people"]:
                    if data["draw"]:
                        data["people"][token]["seen"] = True
                        save(data)
                    return self.send(200, person_page(data, token, reveal=True))
        elif path.startswith("/admin/"):
            if not self.is_admin():
                return
            fields = self.read_form()
            if not hmac.compare_digest(fields.get("csrf", [""])[0].encode(), CSRF.encode()):
                message = "Page expirée, recommencez."
            else:
                with LOCK:
                    data = load()
                    message = act(data, path[7:], fields)
                    save(data)
            return self.send(303, headers=[("Location", "/admin?m=" + quote(message))])
        self.send(404, page("Introuvable", "<p>Lien introuvable.</p>"))


if __name__ == "__main__":
    if PASSWORD in ("", "changez-moi"):
        sys.exit("Définissez ADMIN_PASSWORD (dans docker-compose.yml) avant de démarrer.")
    print(f"Secret Santa prêt sur le port {PORT} (/admin)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
