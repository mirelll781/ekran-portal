#!/usr/bin/env python3
"""Ekran: mali servis za prijave na newsletter (samo standardna biblioteka).

Servis:   python3 server/subscribe.py serve            (sluša na 127.0.0.1:8090, nginx šalje /api/prijava ovdje)
Izvoz:    python3 server/subscribe.py export > lista.csv
Brisanje: python3 server/subscribe.py remove adresa@primjer.com
Baza:     /var/lib/ekran/prijave.db  (promijeni s DB_PATH)
"""
import csv, json, os, re, sqlite3, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("DB_PATH", "/var/lib/ekran/prijave.db")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")
HITS = {}


def db():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS prijave (email TEXT PRIMARY KEY, vrijeme TEXT NOT NULL, saglasnost INTEGER NOT NULL)")
    return con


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
        if self.path.rstrip("/") != "/api/prijava":
            return self.reply(404, {"greska": "Nije pronađeno."})
        ip = self.headers.get("X-Real-IP") or self.client_address[0]
        if limited(ip):
            return self.reply(429, {"greska": "Previše pokušaja. Pokušajte kasnije."})
        try:
            n = min(int(self.headers.get("Content-Length", 0)), 4096)
            raw = self.rfile.read(n).decode("utf8")
            data = json.loads(raw) if raw.strip().startswith("{") else dict(x.split("=", 1) for x in raw.split("&") if "=" in x)
        except Exception:
            return self.reply(400, {"greska": "Neispravan zahtjev."})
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
    else:
        print(__doc__)
