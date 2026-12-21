#!/usr/bin/env python3
"""Ekran: mali servis za prijave na newsletter (samo standardna biblioteka).

Servis:   python3 server/subscribe.py serve            (sluša na 127.0.0.1:8090, nginx šalje /api/prijava ovdje)
Izvoz:    python3 server/subscribe.py export > lista.csv
Brisanje: python3 server/subscribe.py remove adresa@primjer.com
Čitanost: python3 server/subscribe.py statistika [dana]   (brojimo samo putanju i dan, bez IP adresa i kolačića)
          ili na sajtu: /statistika/ (lozinka je STATISTIKA_LOZINKA u /etc/ekran.env, pa: systemctl restart ekran-prijava)
Baza:     /var/lib/ekran/prijave.db  (promijeni s DB_PATH)
"""
import csv, hashlib, hmac, json, os, re, sqlite3, sys, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("DB_PATH", "/var/lib/ekran/prijave.db")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")
HITS = {}
VIEWS = {}
PATH = re.compile(r"^/(?:[a-z0-9-]+/){0,3}$")


def db():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS pogledi (dan TEXT NOT NULL, putanja TEXT NOT NULL, broj INTEGER NOT NULL, PRIMARY KEY (dan, putanja))")
    con.execute("CREATE TABLE IF NOT EXISTS prijave (email TEXT PRIMARY KEY, vrijeme TEXT NOT NULL, saglasnost INTEGER NOT NULL)")
    return con


FAILS = {}


def load_env():
    try:
        for line in open("/etc/ekran.env", encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


def stats(days):
    days = max(1, min(int(days), 365))
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - (days - 1) * 86400))
    con = db()
    try:
        q = lambda sql, *a: con.execute(sql, a).fetchall()
        return {"dana": days, "od": since,
                "dani": q("SELECT dan, SUM(broj) FROM pogledi WHERE dan >= ? GROUP BY dan ORDER BY dan", since),
                "top": q("SELECT putanja, SUM(broj) FROM pogledi WHERE dan >= ? GROUP BY putanja ORDER BY 2 DESC LIMIT 30", since),
                "ukupno": q("SELECT COALESCE(SUM(broj), 0) FROM pogledi WHERE dan >= ?", since)[0][0],
                "danas": q("SELECT COALESCE(SUM(broj), 0) FROM pogledi WHERE dan = ?", time.strftime("%Y-%m-%d"))[0][0],
                "svega": q("SELECT COALESCE(SUM(broj), 0) FROM pogledi")[0][0],
                "prijave": q("SELECT COUNT(*) FROM prijave")[0][0]}
    finally:
        con.close()


def unsubscribe(email, tok):
    secret = os.environ.get("NEWSLETTER_TAJNA", "")
    email = email.strip().lower()
    good = hmac.new(secret.encode(), email.encode(), hashlib.sha256).hexdigest()[:32] if secret else ""
    if not (secret and email and hmac.compare_digest(tok.encode(), good.encode())):
        return 400, {"greska": "Link za odjavu nije ispravan. Pišite nam i odjavićemo vas ručno."}
    with db() as con:
        con.execute("DELETE FROM prijave WHERE email = ?", (email,))
    return 200, {"ok": True}


def limited(ip):
    now = time.time()
    hits = [t for t in HITS.get(ip, []) if now - t < 3600]
    hits.append(now)
    HITS[ip] = hits
    return len(hits) > 10


class H(BaseHTTPRequestHandler):
    server_version = "ekran"

    def reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parts = urllib.parse.urlsplit(self.path)
        if parts.path.rstrip("/") != "/api/prijava":
            return self.reply(404, {"greska": "Nije pronađeno."})
        qs = dict(urllib.parse.parse_qsl(parts.query))
        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        try:
            n = min(int(self.headers.get("Content-Length", 0)), 4096)
            raw = self.rfile.read(n).decode("utf8")
            data = json.loads(raw) if raw.strip().startswith("{") else dict(x.split("=", 1) for x in raw.split("&") if "=" in x)
        except Exception:
            return self.reply(400, {"greska": "Neispravan zahtjev."})
        if "odjava" in qs or "odjava" in data:  # link za odjavu iz newslettera (i "one-click" iz Gmaila/Outlooka)
            src = qs if "odjava" in qs else data
            return self.reply(*unsubscribe(str(src.get("odjava", "")), str(src.get("t", ""))))
        if "statistika" in data:  # stranica /statistika/, zaštićena lozinkom iz /etc/ekran.env
            pw = os.environ.get("STATISTIKA_LOZINKA", "")
            now = time.time()
            fails = [t for t in FAILS.get(ip, []) if now - t < 3600]
            FAILS[ip] = fails
            if not pw:
                return self.reply(503, {"greska": "Statistika nije uključena. Na serveru dodajte STATISTIKA_LOZINKA u /etc/ekran.env i restartujte ekran-prijava."})
            if len(fails) >= 10:
                return self.reply(429, {"greska": "Previše pogrešnih pokušaja. Pokušajte za sat vremena."})
            if not hmac.compare_digest(str(data.get("lozinka", "")).encode(), pw.encode()):
                fails.append(now)
                time.sleep(1)
                return self.reply(403, {"greska": "Pogrešna lozinka."})
            try:
                return self.reply(200, stats(data.get("dana", 30)))
            except (TypeError, ValueError):
                return self.reply(400, {"greska": "Neispravan zahtjev."})
        if "pogled" in data:  # brojač čitanosti stiže na isti endpoint, pa ne treba mijenjati nginx
            path = str(data.get("pogled", ""))[:120]
            now = time.time()
            v = [t for t in VIEWS.get(ip, []) if now - t < 3600]
            if PATH.match(path) and len(v) < 300:
                v.append(now)
                VIEWS[ip] = v
                with db() as con:
                    con.execute("INSERT INTO pogledi VALUES (?, ?, 1) ON CONFLICT(dan, putanja) DO UPDATE SET broj = broj + 1", (time.strftime("%Y-%m-%d"), path))
            return self.reply(200, {"ok": True})
        if limited(ip):
            return self.reply(429, {"greska": "Previše pokušaja. Pokušajte kasnije."})
        if data.get("web"):
            return self.reply(200, {"ok": True})
        email = str(data.get("email", "")).strip().lower()
        if not EMAIL.match(email):
            return self.reply(400, {"greska": "Upišite ispravnu email adresu."})
        if data.get("saglasnost") not in (True, "on", "true", 1, "1"):
            return self.reply(400, {"greska": "Potrebna je vaša saglasnost."})
        with db() as con:
            con.execute("INSERT OR IGNORE INTO prijave VALUES (?, ?, 1)", (email, time.strftime("%Y-%m-%d %H:%M:%S")))
        return self.reply(200, {"ok": True})

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    load_env()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    if cmd == "serve":
        db().close()
        ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8090"))), H).serve_forever()
    elif cmd == "export":
        w = csv.writer(sys.stdout)
        w.writerow(["email", "vrijeme"])
        for row in db().execute("SELECT email, vrijeme FROM prijave ORDER BY vrijeme"):
            w.writerow(row)
    elif cmd == "remove" and len(sys.argv) > 2:
        with db() as con:
            n = con.execute("DELETE FROM prijave WHERE email = ?", (sys.argv[2].strip().lower(),)).rowcount
        print("Obrisano." if n else "Adresa nije pronađena.")
    elif cmd == "statistika":
        days = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 7
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        con = db()
        print(f"Posljednjih {days} dana")
        for d, n in con.execute("SELECT dan, SUM(broj) FROM pogledi WHERE dan > ? GROUP BY dan ORDER BY dan", (since,)):
            print(f"  {d}  {n:6d} pregleda")
        print("Najčitanije:")
        for p, n in con.execute("SELECT putanja, SUM(broj) FROM pogledi WHERE dan > ? GROUP BY putanja ORDER BY 2 DESC LIMIT 15", (since,)):
            print(f"  {n:6d}  {p}")
        print(f"Prijave na newsletter: {con.execute('SELECT COUNT(*) FROM prijave').fetchone()[0]}")
    else:
        print(__doc__)
