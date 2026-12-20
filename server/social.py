#!/usr/bin/env python3
"""Ekran: automatske objave novih vijesti na Telegram kanal (samo standardna biblioteka).

Postavke u /etc/ekran.env:
  TELEGRAM_TOKEN=token od BotFathera
  TELEGRAM_CHAT=@imekanala   (ili brojčani ID kanala)

Pokreće ga update.sh nakon svake gradnje sajta. Ručno:
  sudo -u ekran python3 /opt/ekran/server/social.py          objavi nove vijesti
  sudo -u ekran python3 /opt/ekran/server/social.py test     pošalji najnoviju vijest kao probu

Pri prvom pokretanju postojeće vijesti se samo označe kao objavljene, da se kanal ne zatrpa.
Objavljuju se samo vijesti iz posljednja 3 dana, najviše 5 po pokretanju.
"""
import datetime as dt, html, json, os, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.environ.get("SOCIAL_STATE", "/var/lib/ekran/objavljeno.json")
NAME = {"mreze": "Mreže", "ai": "AI", "tehnologija": "Tehnologija", "alati": "Alati", "vodici": "Vodiči"}


def load_env(path="/etc/ekran.env"):
    try:
        for line in open(path, encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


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


def message(a, url):
    e = html.escape
    tags = "#" + NAME.get(a["cat"], "").replace("ž", "z").replace("č", "c")
    pts = "".join(f"\n• {e(x)}" for x in (a.get("u") or [])[:3])
    return f"<b>{e(a['t'])}</b>\n\n{e(a['k'])}\n{pts}\n\n<a href=\"{e(url)}\">Pročitajte više</a>  {tags}"


def post(a, site):
    url = f"{site}/vijesti/{a['id']}/"
    r = tg("sendMessage", {"chat_id": os.environ["TELEGRAM_CHAT"], "text": message(a, url), "parse_mode": "HTML",
                           "link_preview_options": {"url": url, "prefer_large_media": True, "show_above_text": True}})
    if not r.get("ok"):
        print(f"Telegram greška za {a['id']}: {r.get('description')}")
    return r.get("ok", False)


def main():
    load_env()
    if not os.environ.get("TELEGRAM_TOKEN") or not os.environ.get("TELEGRAM_CHAT"):
        return  # Telegram nije podešen
    site = os.environ.get("SITE_URL", "").rstrip("/")
    arts = json.load(open(os.path.join(ROOT, "site", "news.json"), encoding="utf8")).get("clanci", [])
    arts.sort(key=lambda a: a.get("d", ""))

    if len(sys.argv) > 1 and sys.argv[1] == "test":
        print("Poslano." if arts and post(arts[-1], site) else "Nije poslano.")
        return

    try:
        done = set(json.load(open(STATE)))
    except (OSError, ValueError):
        json.dump([a["id"] for a in arts], open(STATE, "w"))
        print("Telegram: prvo pokretanje, postojeće vijesti označene kao objavljene.")
        return
    since = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    new = [a for a in arts if a.get("id") not in done and a.get("d", "") >= since][:5]
    for a in new:
        if post(a, site):
            done.add(a["id"])
            print(f"Telegram: objavljeno {a['id']}")
        time.sleep(3)
    for a in arts:  # starije neobjavljene se samo označe
        if a.get("d", "") < since:
            done.add(a["id"])
    json.dump(sorted(done), open(STATE + ".tmp", "w"))
    os.replace(STATE + ".tmp", STATE)


if __name__ == "__main__":
    main()
