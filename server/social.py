#!/usr/bin/env python3
"""Ekran: automatske objave novih vijesti na Telegram kanal i Facebook stranicu (samo standardna biblioteka).

Postavke u /etc/ekran.env:
  TELEGRAM_TOKEN=token od BotFathera
  TELEGRAM_CHAT=@imekanala   (ili brojčani ID kanala)
  FB_PAGE_ID=...  i  FB_PAGE_TOKEN=...   (upisuje ih: sudo python3 /opt/ekran/server/social.py facebook)

Pokreće ga update.sh nakon svake gradnje sajta. Ručno:
  sudo -u ekran python3 /opt/ekran/server/social.py          objavi nove vijesti
  sudo -u ekran python3 /opt/ekran/server/social.py test     pošalji najnoviju vijest kao probu (svuda gdje je podešeno)
  sudo -u ekran python3 /opt/ekran/server/social.py sve facebook   objavi SVE vijesti koje još nisu stvarno objavljene
                                                             (od najstarije, pauza 45 s; radi i za telegram)
  sudo python3 /opt/ekran/server/social.py facebook          poveži Facebook stranicu (traži App ID, App Secret i korisnički token)

Pri prvom pokretanju postojeće vijesti se samo označe kao objavljene, da se kanal ne zatrpa.
Objavljuju se samo vijesti iz posljednja 3 dana, najviše 5 po pokretanju.
"""
import datetime as dt, html, json, os, re, sys, time, uuid, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.environ.get("SOCIAL_STATE", "/var/lib/ekran/objavljeno.json")
OUT = os.environ.get("SITE_OUT", "/var/www/ekran/public")
NAME = {"tk": "Tuzlanski kanton", "bih": "BiH i region", "hronika": "Crna hronika", "sport": "Sport", "mreze": "Mreže", "ai": "AI", "tehnologija": "Tehnologija", "alati": "Alati", "vodici": "Vodiči"}


def load_env(path="/etc/ekran.env"):
    try:
        for line in open(path, encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


def photo(a):
    """Današnja fotografija vijesti, iz izgrađenog sajta (og:image), kao lokalni fajl."""
    try:
        page = open(os.path.join(OUT, "vijesti", a["id"], "index.html"), encoding="utf8").read()
        m = re.search(r'property="og:image" content="[^"]*/img/([^"/]+\.(?:jpg|png))"', page)
        path = os.path.join(OUT, "img", m.group(1)) if m else ""
        return path if path and os.path.exists(path) else None
    except OSError:
        return None


def multipart(url, fields, file_field, path):
    b = uuid.uuid4().hex
    ext = ".png" if path.endswith(".png") else ".jpg"
    ctype = "image/png" if ext == ".png" else "image/jpeg"
    body = b""
    for k, v in fields.items():
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += f'--{b}\r\nContent-Disposition: form-data; name="{file_field}"; filename="slika{ext}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
    body += open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as ex:
        try:
            return json.load(ex)
        except Exception:
            return {"ok": False, "description": f"HTTP {ex.code}", "error": {"message": f"HTTP {ex.code}"}}


def tg(method, data):
    api = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
    req = urllib.request.Request(f"{api}/bot{os.environ['TELEGRAM_TOKEN']}/{method}",
                                 data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as ex:
        try:
            return json.load(ex)
        except Exception:
            return {"ok": False, "description": f"HTTP {ex.code}"}


def fb(path, params, post=False):
    url = "https://graph.facebook.com/" + path
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data) if post else urllib.request.Request(url + "?" + data.decode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as ex:
        try:
            return json.load(ex)
        except Exception:
            return {"error": {"message": f"HTTP {ex.code}"}}


def fb_text(a, url=""):
    pts = "".join(f"\n▪️ {x}" for x in (a.get("u") or [])[:3])
    more = f"\n\nPročitajte više: {url}" if url else ""
    return f"{a['t']}\n\n{a['k']}\n{pts}{more}"


def message(a, url):
    e = html.escape
    tags = "#" + {"tk": "Tuzla", "bih": "BiH", "hronika": "Hronika"}.get(a["cat"], NAME.get(a["cat"], "")).replace("ž", "z").replace("č", "c").replace(" ", "")
    pts = "".join(f"\n• {e(x)}" for x in (a.get("u") or [])[:3])
    return f"<b>{e(a['t'])}</b>\n\n{e(a['k'])}\n{pts}\n\n<a href=\"{e(url)}\">Pročitajte više</a>  {tags}"


def post_fb(a, site):
    url = f"{site}/vijesti/{a['id']}/"
    img = photo(a)
    if img:  # objava s fotografijom koju server sam pošalje (radi i bez HTTPS-a)
        r = multipart(f"https://graph.facebook.com/{os.environ['FB_PAGE_ID']}/photos",
                      {"caption": fb_text(a, url), "access_token": os.environ["FB_PAGE_TOKEN"]}, "source", img)
        if r.get("post_id"):
            r["id"] = r["post_id"]  # link na objavu, ne samo na fotografiju
    else:
        r = fb(f"{os.environ['FB_PAGE_ID']}/feed", {"message": fb_text(a), "link": url,
                                                   "access_token": os.environ["FB_PAGE_TOKEN"]}, post=True)
    if "id" not in r:
        print(f"Facebook greška za {a['id']}: {r.get('error', {}).get('message')}")
    else:
        print(f"Facebook objava: https://www.facebook.com/{r['id']}")
    return "id" in r


def post(a, site):
    url = f"{site}/vijesti/{a['id']}/"
    img = photo(a)
    if img:
        api = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
        text = message(a, url)
        if len(text) > 1000:
            text = message(dict(a, u=[]), url)
        r = multipart(f"{api}/bot{os.environ['TELEGRAM_TOKEN']}/sendPhoto",
                      {"chat_id": os.environ["TELEGRAM_CHAT"], "caption": text, "parse_mode": "HTML"}, "photo", img)
        if not r.get("ok"):
            print(f"Telegram greška za {a['id']}: {r.get('description')}")
        return r.get("ok", False)
    r = tg("sendMessage", {"chat_id": os.environ["TELEGRAM_CHAT"], "text": message(a, url), "parse_mode": "HTML",
                           "link_preview_options": {"url": url, "prefer_large_media": True, "show_above_text": True}})
    if not r.get("ok"):
        print(f"Telegram greška za {a['id']}: {r.get('description')}")
    return r.get("ok", False)


def connect_facebook():
    """Iz kratkotrajnog korisničkog tokena pravi trajni token stranice i upisuje ga u /etc/ekran.env."""
    print("Upiši podatke iz developers.facebook.com (ništa od ovoga ne šalji u chat).")
    app_id = input("App ID: ").strip()
    secret = input("App Secret: ").strip()
    user = input("User token iz Graph API Explorera: ").strip()
    r = fb("oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret, "fb_exchange_token": user})
    if "access_token" not in r:
        sys.exit("Greška: " + str(r.get("error", {}).get("message")))
    pages = fb("me/accounts", {"access_token": r["access_token"], "fields": "id,name,access_token,tasks"}).get("data", [])
    if not pages:
        sys.exit("Nije pronađena nijedna stranica. Provjeri da si u Exploreru dao dozvolu za stranicu.")
    for i, p in enumerate(pages, 1):
        print(f"  {i}. {p['name']}")
    p = pages[int(input("Broj stranice: ").strip() or 1) - 1]
    lines = [l for l in open("/etc/ekran.env", encoding="utf8") if not l.startswith(("FB_PAGE_ID=", "FB_PAGE_TOKEN="))]
    lines += [f"FB_PAGE_ID={p['id']}\n", f"FB_PAGE_TOKEN={p['access_token']}\n"]
    open("/etc/ekran.env", "w", encoding="utf8").writelines(lines)
    print(f"Povezano: {p['name']}. Proba: sudo -u ekran python3 /opt/ekran/server/social.py test")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "facebook":
        return connect_facebook()
    load_env()
    chans = {}
    if os.environ.get("TELEGRAM_TOKEN") and os.environ.get("TELEGRAM_CHAT"):
        chans["telegram"] = post
    if os.environ.get("FB_PAGE_ID") and os.environ.get("FB_PAGE_TOKEN"):
        chans["facebook"] = post_fb
    if not chans:
        return
    site = os.environ.get("SITE_URL", "").rstrip("/")
    arts = json.load(open(os.path.join(ROOT, "site", "news.json"), encoding="utf8")).get("clanci", [])
    arts.sort(key=lambda a: a.get("d", ""))

    try:
        state = json.load(open(STATE))
    except (OSError, ValueError):
        state = {}
    if isinstance(state, list):  # stari format: samo Telegram
        state = {"telegram": state}

    def save():  # spoji sa stanjem na disku, da se dva pokretanja u isto vrijeme ne pobrišu
        try:
            disk = json.load(open(STATE))
            disk = {"telegram": disk} if isinstance(disk, list) else disk
        except (OSError, ValueError):
            disk = {}
        for k, v in disk.items():
            state[k] = sorted(set(state.get(k, [])) | set(v))
        tmp = f"{STATE}.{os.getpid()}.tmp"
        json.dump(state, open(tmp, "w"))
        os.replace(tmp, STATE)

    def mark(name, a):  # "name" = obrađeno, "name_log" = stvarno objavljeno
        state[name] = sorted(set(state.get(name, [])) | {a["id"]})
        state[name + "_log"] = sorted(set(state.get(name + "_log", [])) | {a["id"]})

    if len(sys.argv) > 1 and sys.argv[1] == "test":
        for name, fn in chans.items():
            ok = bool(arts) and fn(arts[-1], site)
            print(f"{name}: " + ("Poslano." if ok else "Nije poslano."))
        return

    if len(sys.argv) > 2 and sys.argv[1] == "sve":
        name = sys.argv[2]
        if name not in chans:
            sys.exit(f"Kanal '{name}' nije podešen.")
        todo = [a for a in arts if a["id"] not in set(state.get(name + "_log", []))]
        print(f"{name}: objavljujem {len(todo)} vijesti, oko {len(todo) * 45 // 60 + 1} min. Ne zatvaraj terminal.")
        for i, a in enumerate(todo, 1):
            if chans[name](a, site):
                mark(name, a)
                save()
                print(f"  {i}/{len(todo)} {a['id']}")
            if i < len(todo):
                time.sleep(float(os.environ.get("SOCIAL_PAUSE", 45)))
        print("Gotovo.")
        return
    since = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    for name, fn in chans.items():
        if name not in state:
            state[name] = [a["id"] for a in arts]
            print(f"{name}: prvo pokretanje, postojeće vijesti označene kao objavljene.")
            continue
        done = set(state[name])
        for a in [a for a in arts if a.get("id") not in done and a.get("d", "") >= since][:5]:
            if fn(a, site):
                done.add(a["id"])
                state[name + "_log"] = sorted(set(state.get(name + "_log", [])) | {a["id"]})
                print(f"{name}: objavljeno {a['id']}")
            time.sleep(3)
        done |= {a["id"] for a in arts if a.get("d", "") < since}  # starije se samo označe
        state[name] = sorted(done)
    save()


if __name__ == "__main__":
    main()
