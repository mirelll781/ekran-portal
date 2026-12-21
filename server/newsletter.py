#!/usr/bin/env python3
"""Ekran: jutarnji newsletter s novim vijestima (samo standardna biblioteka).

Podešavanje (jednom):
  sudo python3 /opt/ekran/server/newsletter.py podesi        upiše SMTP podatke u /etc/ekran.env (pita redom)
  sudo -u ekran python3 /opt/ekran/server/newsletter.py test vasa@adresa.com    pošalje probni mail samo na tu adresu
  sudo -u ekran python3 /opt/ekran/server/newsletter.py pregled > /tmp/nl.html  samo napravi HTML, ništa ne šalje

Automatsko slanje: ekran-newsletter.timer (radnim danima od 7:30 do 9:30, svakih 15 minuta provjerava).
Mail ode jednom dnevno, čim su današnje vijesti na sajtu (najkasnije u 9:30), i to samo ako ima vijesti
koje još nisu bile u newsletteru. Ručno: sudo -u ekran python3 /opt/ekran/server/newsletter.py posalji

Postavke u /etc/ekran.env:
  SMTP_HOST, SMTP_PORT (587 = STARTTLS, 465 = SSL), SMTP_USER, SMTP_PASS
  NEWSLETTER_FROM   npr. Ekran <vijesti@ekranvijesti.online>  (adresa mora biti potvrđena u Brevu)
  NEWSLETTER_TAJNA  slučajan niz za linkove za odjavu (podesi ga sam pravi)
"""
import datetime as dt, getpass, hashlib, hmac, html, json, os, re, secrets, smtplib, sqlite3, ssl, sys, time, urllib.parse
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Sarajevo")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "site", "news.json")
OUT = os.environ.get("SITE_OUT", "/var/www/ekran/public")
ENV = "/etc/ekran.env"
NAME = {"tk": "Tuzlanski kanton", "bih": "BiH i region", "hronika": "Crna hronika", "sport": "Sport", "mreze": "Mreže", "ai": "AI", "tehnologija": "Tehnologija", "alati": "Alati", "vodici": "Vodiči"}
MON = ["januara", "februara", "marta", "aprila", "maja", "juna", "jula", "augusta", "septembra", "oktobra", "novembra", "decembra"]
DANI = ["ponedjeljak", "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja"]
ROK = (9, 30)  # ako današnje vijesti ne stignu do tada, šalje se ono što ima
MAX = 10
e = html.escape


def load_env():
    try:
        for line in open(ENV, encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


def db():
    con = sqlite3.connect(os.environ.get("DB_PATH", "/var/lib/ekran/prijave.db"))
    con.execute("CREATE TABLE IF NOT EXISTS prijave (email TEXT PRIMARY KEY, vrijeme TEXT NOT NULL, saglasnost INTEGER NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS nl_vijesti (id TEXT PRIMARY KEY, dan TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS nl_slanja (dan TEXT NOT NULL, email TEXT NOT NULL, PRIMARY KEY (dan, email))")
    return con


def token(email):
    return hmac.new(os.environ["NEWSLETTER_TAJNA"].encode(), email.lower().encode(), hashlib.sha256).hexdigest()[:32]


def site():
    return os.environ.get("SITE_URL", "https://example.com").rstrip("/"), os.environ.get("SITE_NAME", "Ekran")


def photo_url(a, url):
    """Današnja slika vijesti iz izgrađenog sajta (og:image), ako postoji."""
    try:
        page = open(os.path.join(OUT, "vijesti", a["id"], "index.html"), encoding="utf8").read()
        m = re.search(r'property="og:image" content="([^"]*/img/[^"]+)"', page)
        return html.unescape(m.group(1)) if m else None
    except OSError:
        return None


def dat(d):
    return f"{d.day}. {MON[d.month - 1]} {d.year}."


def render(arts, intro, email):
    url, name = site()
    today = dt.datetime.now(TZ).date()
    odj = f"{url}/odjava/?" + urllib.parse.urlencode({"e": email, "t": token(email)})
    utm = "?utm_source=newsletter&utm_medium=email"
    blocks, text = [], [f"{name}: jutarnji pregled, {DANI[today.weekday()]}, {dat(today)}", ""]
    if intro:
        text += [intro, ""]
    for i, a in enumerate(arts):
        link = f"{url}/vijesti/{a['id']}/{utm}"
        img = photo_url(a, url) if i == 0 else None
        pts = "".join(f'<li style="margin:0 0 4px">{e(x)}</li>' for x in a.get("u", [])[:3])
        blocks.append(f"""<tr><td style="padding:0 0 28px">
{f'<a href="{e(link)}"><img src="{e(img)}" width="560" alt="" style="display:block;width:100%;max-width:560px;height:auto;border-radius:10px;margin:0 0 14px"></a>' if img else ''}
<div style="font:600 12px/1.4 Arial,sans-serif;color:#e5372a;text-transform:uppercase;letter-spacing:.06em;margin:0 0 6px">{e(NAME.get(a['cat'], ''))}</div>
<a href="{e(link)}" style="font:800 21px/1.25 Arial,sans-serif;color:#111318;text-decoration:none">{e(a['t'])}</a>
<p style="font:16px/1.55 Arial,sans-serif;color:#333;margin:8px 0 8px">{e(a['k'])}</p>
{f'<ul style="font:15px/1.5 Arial,sans-serif;color:#444;margin:0 0 8px;padding-left:20px">{pts}</ul>' if pts else ''}
<a href="{e(link)}" style="font:600 15px Arial,sans-serif;color:#e5372a">Pročitajte više</a></td></tr>""")
        text += [f"{NAME.get(a['cat'], '')}: {a['t']}", a["k"], link, ""]
    text += ["", f"Odjava: {odj}"]
    body = f"""<!doctype html><html lang="bs"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(name)}</title></head>
<body style="margin:0;background:#f3f4f6">
<div style="display:none;max-height:0;overflow:hidden">{e(arts[0]['t'])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f6"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border-radius:14px">
<tr><td style="background:#111318;border-radius:14px 14px 0 0;padding:20px 20px"><a href="{e(url)}/{utm}" style="font:800 28px/1 Arial,sans-serif;color:#ffffff;text-decoration:none">{e(name.lower())}<span style="color:#e5372a">.</span></a>
<div style="font:14px Arial,sans-serif;color:#c9ccd3;margin-top:6px">Jutarnji pregled · {DANI[today.weekday()]}, {dat(today)}</div></td></tr>
<tr><td style="padding:24px 20px 0">
{f'<p style="font:16px/1.55 Arial,sans-serif;color:#333;margin:0 0 24px">{e(intro)}</p>' if intro else ''}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(blocks)}</table></td></tr>
<tr><td style="padding:0 20px 24px"><a href="{e(url)}/{utm}" style="display:inline-block;background:#e5372a;color:#fff;font:600 15px Arial,sans-serif;padding:12px 20px;border-radius:10px;text-decoration:none">Sve vijesti na portalu</a></td></tr>
</table>
<p style="font:13px/1.5 Arial,sans-serif;color:#6b7280;max-width:600px;margin:16px auto 0">Ovaj mail dobijate jer ste se prijavili na jutarnji pregled portala {e(name)}.<br>
<a href="{e(odj)}" style="color:#6b7280">Odjavite se jednim klikom</a> · <a href="{e(url)}/privatnost/" style="color:#6b7280">Privatnost</a></p>
</td></tr></table></body></html>"""
    return body, "\n".join(text), odj


def message(arts, intro, email):
    url, name = site()
    body, text, odj = render(arts, intro, email)
    frm = os.environ["NEWSLETTER_FROM"]
    m = EmailMessage()
    m["Subject"] = arts[0]["t"] + (f" i još {len(arts) - 1}" if len(arts) > 1 else "")
    m["From"] = frm
    m["To"] = email
    m["Message-ID"] = make_msgid(domain=parseaddr(frm)[1].split("@")[-1] or None)
    one_click = f"{url}/api/prijava?" + urllib.parse.urlencode({"odjava": email, "t": token(email)})
    m["List-Unsubscribe"] = f"<{one_click}>"
    m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m.set_content(text)
    m.add_alternative(body, subtype="html")
    return m


class Smtp:
    def __enter__(self):
        host, port = os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587"))
        ctx = ssl.create_default_context()
        self.s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60) if port == 465 else smtplib.SMTP(host, port, timeout=60)
        if port != 465:
            self.s.starttls(context=ctx)
        self.s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        return self.s

    def __exit__(self, *a):
        try:
            self.s.quit()
        except Exception:
            pass


def pending(con):
    data = json.load(open(SRC, encoding="utf8"))
    sent = {r[0] for r in con.execute("SELECT id FROM nl_vijesti")}
    since = (dt.datetime.now(TZ).date() - dt.timedelta(days=4)).isoformat()
    arts = [a for a in data.get("clanci", []) if a.get("id") and a.get("d", "") >= since and a["id"] not in sent]
    arts.sort(key=lambda a: (a["d"], a.get("izbor", False)), reverse=True)
    lead = [a for a in arts if a["cat"] != "vodici"]
    return data, lead + [a for a in arts if a["cat"] == "vodici"]


def need():
    missing = [k for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "NEWSLETTER_FROM", "NEWSLETTER_TAJNA") if not os.environ.get(k)]
    if missing:
        sys.exit("Newsletter nije podešen (nedostaje: " + ", ".join(missing) + "). Pokrenite: sudo python3 /opt/ekran/server/newsletter.py podesi")


def send_all(force=False):
    need()
    con = db()
    today = dt.datetime.now(TZ).date().isoformat()
    data, arts = pending(con)
    now = dt.datetime.now(TZ)
    if not force and data.get("azurirano") != today and (now.hour, now.minute) < ROK:
        print("Današnje vijesti još nisu na sajtu, čekam sljedeću provjeru.")
        return
    if not arts:
        print("Nema novih vijesti za newsletter.")
        return
    done = {r[0] for r in con.execute("SELECT email FROM nl_slanja WHERE dan = ?", (today,))}
    emails = [r[0] for r in con.execute("SELECT email FROM prijave ORDER BY vrijeme") if r[0] not in done]
    if done and not emails:
        print("Današnji newsletter je već poslan.")
        return
    intro = (data.get("newsletter") or "").strip()
    ok = bad = 0
    if emails:
        with Smtp() as s:
            for em in emails:
                try:
                    s.send_message(message(arts[:MAX], intro, em))
                    with con:
                        con.execute("INSERT OR IGNORE INTO nl_slanja VALUES (?, ?)", (today, em))
                    ok += 1
                except smtplib.SMTPRecipientsRefused:
                    bad += 1
                except smtplib.SMTPServerDisconnected:
                    raise
                except Exception as ex:
                    bad += 1
                    print(f"Greška za jednu adresu: {ex}", file=sys.stderr)
                time.sleep(0.2)
    with con:
        con.executemany("INSERT OR IGNORE INTO nl_vijesti VALUES (?, ?)", [(a["id"], today) for a in arts])
    print(f"Newsletter poslan: {ok} adresa, {bad} grešaka, {min(len(arts), MAX)} vijesti u mailu.")


def setup():
    if os.geteuid() != 0:
        sys.exit("Pokrenite sa sudo: sudo python3 /opt/ekran/server/newsletter.py podesi")
    print("Podaci iz Breva: Settings > SMTP & API > SMTP. Ništa od ovoga ne šaljite u chat.")
    host = input("SMTP server [smtp-relay.brevo.com]: ").strip() or "smtp-relay.brevo.com"
    port = input("Port [587]: ").strip() or "587"
    user = input("Login (korisničko ime za SMTP): ").strip()
    pw = getpass.getpass("SMTP ključ (ne prikazuje se dok kucate): ").strip()
    url = os.environ.get("SITE_URL", "").split("//")[-1] or "ekranvijesti.online"
    frm_mail = input(f"Adresa pošiljaoca, potvrđena u Brevu [vijesti@{url}]: ").strip() or f"vijesti@{url}"
    frm = formataddr((os.environ.get("SITE_NAME", "Ekran"), frm_mail))
    if not (user and pw and port.isdigit()):
        sys.exit("Login, ključ i port su obavezni. Ništa nije promijenjeno.")
    keep = os.environ.get("NEWSLETTER_TAJNA") or secrets.token_hex(24)
    keys = ("SMTP_HOST=", "SMTP_PORT=", "SMTP_USER=", "SMTP_PASS=", "NEWSLETTER_FROM=", "NEWSLETTER_TAJNA=")
    lines = [l for l in open(ENV, encoding="utf8") if not l.startswith(keys)]
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    lines += [f"SMTP_HOST={host}\n", f"SMTP_PORT={port}\n", f"SMTP_USER={user}\n", f"SMTP_PASS={pw}\n",
              f"NEWSLETTER_FROM={frm}\n", f"NEWSLETTER_TAJNA={keep}\n"]
    st = os.stat(ENV)
    open(ENV, "w", encoding="utf8").writelines(lines)
    os.chown(ENV, st.st_uid, st.st_gid)
    os.chmod(ENV, st.st_mode & 0o777)
    for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "NEWSLETTER_FROM"):
        os.environ[k] = {"SMTP_HOST": host, "SMTP_PORT": port, "SMTP_USER": user, "SMTP_PASS": pw, "NEWSLETTER_FROM": frm}[k]
    try:
        with Smtp():
            pass
        print("Spojeno na SMTP server, prijava uspješna.")
    except Exception as ex:
        print(f"Podaci su upisani, ali prijava na SMTP nije uspjela: {ex}")
    print("Sada: systemctl restart ekran-prijava  (za linkove za odjavu), pa probni mail:")
    print("  sudo -u ekran python3 /opt/ekran/server/newsletter.py test vasa@adresa.com")


def main():
    load_env()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "posalji"
    if cmd == "podesi":
        return setup()
    if cmd == "pregled":
        os.environ.setdefault("NEWSLETTER_TAJNA", "pregled")
        data, arts = pending(db())
        arts = arts or json.load(open(SRC, encoding="utf8"))["clanci"][:5]
        return print(render(arts[:MAX], (data.get("newsletter") or "").strip(), "primjer@example.com")[0])
    if cmd == "test" and len(sys.argv) > 2:
        need()
        data = json.load(open(SRC, encoding="utf8"))
        arts = sorted(data["clanci"], key=lambda a: a["d"], reverse=True)[:5]
        with Smtp() as s:
            s.send_message(message(arts, (data.get("newsletter") or "").strip(), sys.argv[2].strip()))
        return print(f"Probni mail poslan na {sys.argv[2]}. Provjerite i folder za spam.")
    if cmd in ("posalji", "odmah"):
        return send_all(force=(cmd == "odmah"))
    print(__doc__)


if __name__ == "__main__":
    main()
