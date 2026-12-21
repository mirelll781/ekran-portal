#!/usr/bin/env python3
"""Ekran: gradi statički sajt iz site/news.json.

Pokretanje:  python3 server/build.py --out /var/www/ekran
Postavke (env ili /etc/ekran.env):
  SITE_URL     npr. https://ekran.ba
  SITE_NAME    npr. Ekran
  PIXABAY_KEY  besplatni ključ sa pixabay.com/api/docs (bez njega sajt radi, ali bez fotografija)
  PEXELS_KEY   (neobavezno) ključ sa pexels.com/api, koristi se ako Pixabay ništa ne nađe
  CACHE_DIR    gdje se čuvaju preuzete slike (zadano /var/lib/ekran/images)
Koristi samo standardnu Python biblioteku.
"""
import argparse, sqlite3, datetime as dt, html, json, os, re, shutil, sys, tempfile, urllib.parse, urllib.request
from email.utils import format_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(ROOT, "templates")

CATS = [("tk", "Tuzlanski kanton"), ("bih", "BiH i region"), ("hronika", "Crna hronika"), ("sport", "Sport"), ("mreze", "Mreže"), ("ai", "AI"),
        ("tehnologija", "Tehnologija"), ("alati", "Alati"), ("vodici", "Vodiči")]
NAME = dict(CATS)
FALLBACK_Q = {"tk": "city street europe", "bih": "european city panorama", "sport": "stadium sport crowd", "hronika": "police car night street", "mreze": "social media phone", "ai": "artificial intelligence abstract", "tehnologija": "technology circuit",
              "alati": "workspace laptop", "vodici": "notebook checklist"}
MON = ["januara", "februara", "marta", "aprila", "maja", "juna", "jula", "augusta", "septembra", "oktobra", "novembra", "decembra"]
ID_RE = re.compile(r"^[a-z0-9-]{1,80}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_env():
    path = "/etc/ekran.env"
    if os.path.exists(path):
        for line in open(path, encoding="utf8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


e = html.escape


def dat(s):
    y, m, d = map(int, s.split("-"))
    return f"{d}. {MON[m-1]} {y}."


def minutes(a):
    words = len((" ".join(a["b"]) + " " + a.get("z", "")).split())
    return max(1, round(words / 200))


def valid(a):
    return (isinstance(a, dict) and ID_RE.match(str(a.get("id", ""))) and a.get("cat") in NAME
            and DATE_RE.match(str(a.get("d", ""))) and a.get("t") and a.get("k")
            and isinstance(a.get("b"), list) and a["b"])


# ---------- slike (Pexels) ----------
def pexels_search(q, key):
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode({"query": q, "per_page": 15, "orientation": "landscape"})
    req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "ekran-build/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("photos", [])


def pixabay_search(q, key):
    url = "https://pixabay.com/api/?" + urllib.parse.urlencode({"key": key, "q": q[:100], "image_type": "photo",
                                                               "orientation": "horizontal", "safesearch": "true", "per_page": 20})
    req = urllib.request.Request(url, headers={"User-Agent": "ekran-build/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        hits = json.load(r).get("hits", [])
    out = []
    for h in hits:
        user = h.get("user", "")
        out.append({"id": "pb" + str(h["id"]), "big": h.get("largeImageURL"), "small": h.get("webformatURL"),
                    "author": user, "author_url": f"https://pixabay.com/users/{user}-{h.get('user_id', '')}/",
                    "page": h.get("pageURL", "https://pixabay.com"), "alt": h.get("tags", ""), "src": "Pixabay"})
    return [x for x in out if x["big"] and x["small"]]


def pexels_norm(q, key):
    return [{"id": "px" + str(p["id"]), "big": p["src"]["large2x"], "small": p["src"]["large"],
             "author": p.get("photographer", ""), "author_url": p.get("photographer_url", ""),
             "page": p.get("url", ""), "alt": p.get("alt", ""), "src": "Pexels"} for p in pexels_search(q, key)]


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "ekran-build/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r, open(path + ".part", "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(path + ".part", path)


VARIANTS = 3
NO_ORIG = {"hronika"}


# ---------- originalne slike iz izvora vijesti (og:image) ----------
UA = "Mozilla/5.0 (compatible; EkranBot/1.0; +https://ekranvijesti.online)"
META_RX = re.compile(r"<meta\b[^>]*>", re.I)
ATTR_RX = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def og_image_url(page_url):
    """Vraća URL glavne slike stranice (og:image ili twitter:image), ili None."""
    req = urllib.request.Request(page_url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=20) as r:
        if "html" not in (r.headers.get("Content-Type") or "html"):
            return None
        raw = r.read(1_500_000)
        base = r.geturl()
    page = raw.decode("utf-8", "replace")
    found = {}
    for tag_ in META_RX.findall(page):
        at = {m.group(1).lower(): html.unescape(m.group(3) if m.group(3) is not None else m.group(4)) for m in ATTR_RX.finditer(tag_)}
        key = (at.get("property") or at.get("name") or "").lower()
        if key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src") and at.get("content"):
            found.setdefault(key, at["content"].strip())
    for key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src"):
        if found.get(key):
            u = urllib.parse.urljoin(base, found[key])
            if u.startswith("https://") or u.startswith("http://"):
                return u
    return None


def img_info(data):
    """(format, širina, visina) iz zaglavlja JPEG/PNG/WebP fajla, bez dodatnih biblioteka."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return "png", int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", 0, 0
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            mk = data[i + 1]
            if mk in (0xD8, 0x01) or 0xD0 <= mk <= 0xD7:
                i += 2
                continue
            ln = int.from_bytes(data[i + 2:i + 4], "big")
            if mk in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                return "jpg", int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            i += 2 + ln
        return "jpg", 0, 0
    return None, 0, 0


def save_original(data, cache, base):
    """Sprema sliku kao JPEG (uz Pillow) ili u izvornom formatu JPEG/PNG. Vraća (veliki, mali) fajl ili None."""
    fmt, wd, ht = img_info(data)
    try:
        from PIL import Image  # neobavezno: apt install python3-pil (pretvara WebP i pravi manju verziju)
        import io
        im = Image.open(io.BytesIO(data))
        im.load()
        if im.width < 500 or im.height < 250:
            return None
        im = im.convert("RGB")
        big, small = base + ".jpg", base + "-s.jpg"
        b = im.copy()
        b.thumbnail((1600, 1600))
        b.save(os.path.join(cache, big), "JPEG", quality=85, optimize=True)
        s = im.copy()
        s.thumbnail((800, 800))
        s.save(os.path.join(cache, small), "JPEG", quality=80, optimize=True)
        return big, small
    except ImportError:
        pass
    except Exception:
        return None
    if fmt not in ("jpg", "png") or (wd and wd < 500) or (ht and ht < 250):
        return None
    big = f"{base}.{fmt}"
    with open(os.path.join(cache, big), "wb") as f:
        f.write(data)
    return big, big


def original_image(a, cache):
    """Pokušava preuzeti glavnu sliku s izvora vijesti, redom kojim su izvori navedeni."""
    for name, url in a.get("s", [])[:3]:
        try:
            iu = og_image_url(url)
            if not iu:
                continue
            req = urllib.request.Request(iu, headers={"User-Agent": UA, "Referer": url})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(15_000_000)
            files = save_original(data, cache, f"{a['id']}-o")
            if files:
                return {"file": files[0], "small": files[1], "photo_id": "o-" + a["id"], "author": name,
                        "author_url": url, "page": url, "alt": a["t"], "src": "izvor", "orig": True}
        except Exception as ex:
            print(f"Nema originalne slike za {a['id']} ({url}): {ex}", file=sys.stderr)
    return None


def ensure_images(arts, cache):
    """Za svaku vijest prvo traži originalnu sliku s izvora; ako je nema, čuva do 3 stock fotografije koje se smjenjuju."""
    os.makedirs(cache, exist_ok=True)
    meta_path = os.path.join(cache, "images.json")
    meta = json.load(open(meta_path, encoding="utf8")) if os.path.exists(meta_path) else {}
    for k, m in list(meta.items()):  # stari format (jedna slika) -> lista varijanti
        if "variants" not in m:
            meta[k] = {"variants": [m], "tried": False}
    if os.environ.get("ORIGINALNE_SLIKE", "1") != "0":
        for a in arts:
            if a["cat"] in NO_ORIG:  # crna hronika: samo ilustrativne fotografije, nikad fotografije žrtava ili mjesta nesreće
                continue
            entry = meta.setdefault(a["id"], {"variants": [], "tried": False})
            if entry.get("orig_tried"):
                continue
            o = original_image(a, cache)
            if o:
                entry["variants"] = [o]
                entry["tried"] = True  # ne traži više stock fotografije za ovu vijest
            entry["orig_tried"] = True
            json.dump(meta, open(meta_path, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    used = {str(v.get("photo_id", v.get("pexels_id"))) for m in meta.values() for v in m["variants"]}
    providers = []
    if os.environ.get("PIXABAY_KEY"):
        providers.append(lambda q: pixabay_search(q, os.environ["PIXABAY_KEY"]))
    if os.environ.get("PEXELS_KEY"):
        providers.append(lambda q: pexels_norm(q, os.environ["PEXELS_KEY"]))
    if not providers:
        print("Nema PIXABAY_KEY ni PEXELS_KEY: preskačem preuzimanje slika.", file=sys.stderr)
        return meta
    for a in arts:
        entry = meta.setdefault(a["id"], {"variants": [], "tried": False})
        entry["variants"] = [v for v in entry["variants"] if os.path.exists(os.path.join(cache, v["file"]))]
        if len(entry["variants"]) >= VARIANTS or entry.get("tried"):
            continue
        photos = []
        for find in providers:
            for q in [a.get("slika"), FALLBACK_Q[a["cat"]]]:
                if not q or len(photos) >= VARIANTS * 2:
                    continue
                try:
                    photos += find(str(q)[:80])
                except Exception as ex:
                    print(f"Greška pri traženju slike za {a['id']}: {ex}", file=sys.stderr)
                    break
            if photos:
                break
        for pick in photos:
            if len(entry["variants"]) >= VARIANTS:
                break
            if pick["id"] in used:
                continue
            n = len(entry["variants"])
            big, small = f"{a['id']}-{n}.jpg", f"{a['id']}-{n}-s.jpg"
            try:
                download(pick["big"], os.path.join(cache, big))
                download(pick["small"], os.path.join(cache, small))
            except Exception as ex:
                print(f"Ne mogu preuzeti sliku za {a['id']}: {ex}", file=sys.stderr)
                continue
            used.add(pick["id"])
            entry["variants"].append({"file": big, "small": small, "photo_id": pick["id"], "author": pick["author"],
                                      "author_url": pick["author_url"], "page": pick["page"],
                                      "alt": pick["alt"] or a["t"], "src": pick["src"]})
        entry["tried"] = bool(photos)  # ne pretražuj istu vijest ponovo (pravilo keširanja)
        json.dump(meta, open(meta_path, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    return meta


def todays(meta, today):
    """Bira jednu varijantu po vijesti; mijenja se svaki dan, a ista slika se ne ponavlja na naslovnoj."""
    out, seen = {}, set()
    day = today.toordinal()
    for k in sorted(meta):
        vs = meta[k].get("variants", [])
        if not vs:
            continue
        start = (day + sum(map(ord, k))) % len(vs)
        pick = next((vs[(start + i) % len(vs)] for i in range(len(vs)) if vs[(start + i) % len(vs)]["photo_id"] not in seen), vs[start])
        seen.add(pick["photo_id"])
        out[k] = pick
    return out


# ---------- teme, sažetak, statistika ----------
TOPICS = [("tuzla", "Tuzla", r"\btuzl"), ("fudbal", "Fudbal", r"fudbal|nogomet|\bfk\b"), ("kosarka", "Košarka", r"košark|\bokk\b|\bkk\b"),
          ("instagram", "Instagram", r"instagram|reels"), ("tiktok", "TikTok", r"tiktok"), ("facebook", "Facebook", r"facebook"),
          ("whatsapp", "WhatsApp", r"whatsapp"), ("youtube", "YouTube", r"youtube"), ("threads", "Threads", r"threads"),
          ("linkedin", "LinkedIn", r"linkedin"), ("snapchat", "Snapchat", r"snapchat"), ("x-twitter", "X", r"\bx-a\b|\bna x-u\b|twitter|\bgrok"),
          ("meta", "Meta", r"(?-i:\bMet(?:a|e|i|u|om)\b)"), ("google", "Google", r"google|gemini|nano banana"), ("openai", "OpenAI i ChatGPT", r"openai|chatgpt|\bgpt"),
          ("microsoft", "Microsoft", r"microsoft|copilot|azure"), ("apple", "Apple", r"\bapple|\bsiri|iphone"), ("canva", "Canva", r"canva"),
          ("spotify", "Spotify", r"spotify"), ("ai-agenti", "AI agenti", r"\bagent"), ("ai-slike", "AI slike i video", r"ai slik|ai video|generisan|nano banana|thumbnail"),
          ("eu", "EU i regulativa", r"evropsk|\beu\b|regulat"), ("oglasavanje", "Oglašavanje", r"oglas|reklam|\bads\b"),
          ("sigurnost", "Sigurnost", r"sigurnost|prevar|hakersk|lozink|phishing"), ("ispadi", "Ispadi servisa", r"ispad|nedostup|nisu radil|nije radil|\bpao\b|\bpal[aie] su|prekid")]
TOPIC_NAME = {k: v for k, v, _ in TOPICS}


def topics(a):
    if isinstance(a.get("teme"), list):
        return [t for t in a["teme"] if t in TOPIC_NAME][:6]
    txt = " ".join([a["t"], a["k"]] + a["b"])
    return [k for k, _, rx in TOPICS if re.search(rx, txt, re.I)][:6]


def ukratko(a):
    if isinstance(a.get("u"), list) and a["u"]:
        return [str(x) for x in a["u"]][:4]
    return []  # bez polja "u" okvir se ne prikazuje (prve rečenice bi samo ponovile tekst)


def popular(db, days=7):
    """Najčitanije iz baze brojača (samo putanja i datum, bez IP adresa i kolačića)."""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        rows = con.execute("SELECT putanja, SUM(broj) FROM pogledi WHERE dan >= ? AND putanja LIKE '/vijesti/%' GROUP BY putanja ORDER BY 2 DESC LIMIT 20", (since,)).fetchall()
        con.close()
        return [(p.strip("/").split("/")[-1], n) for p, n in rows]
    except Exception:
        return []


def week_key(d):
    y, w, _ = dt.date.fromisoformat(d).isocalendar()
    return f"{y}-{w:02d}"


def week_range(key):
    y, w = map(int, key.split("-"))
    a = dt.date.fromisocalendar(y, w, 1)
    b = a + dt.timedelta(days=6)
    first = f"{a.day}. {MON[a.month - 1]}" if a.month != b.month else f"{a.day}."
    return f"{first} – {b.day}. {MON[b.month - 1]} {b.year}."


# ---------- HTML dijelovi ----------
def page(cfg, title, desc, body, path="/", og_image=None, extra_head=""):
    url = cfg["url"] + path
    img = og_image or cfg["url"] + "/assets/og.png"
    nav = "".join(f'<a href="/kategorija/{k}/"{" aria-current=page" if path.startswith(f"/kategorija/{k}/") else ""}>{e(v)}</a>' for k, v in CATS)
    tick = cfg["ticker"]
    return f"""<!DOCTYPE html>
<html lang="bs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:site_name" content="{e(cfg['name'])}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:image" content="{e(img)}">
<meta property="og:locale" content="bs_BA">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#111318">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="alternate" type="application/rss+xml" title="{e(cfg['name'])}" href="/feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Manrope:wght@700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/style.css?v={cfg['ver']}">
{extra_head}
</head>
<body>
<header class="hd">
 <div class="w bar"><a class="logo" href="/">{e(cfg['name'].lower())}<b>.</b></a>
  <form class="sf" action="/pretraga/" method="get" role="search"><label class="vh" for="q-top">Pretraga</label><input id="q-top" name="q" type="search" placeholder="Pretraži vijesti" autocomplete="off"><button type="submit" aria-label="Traži"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M16.5 16.5 21 21" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg></button></form>
  <a class="btn" href="#jutro">Jutarnji pregled</a></div>
 <nav class="w nav" aria-label="Kategorije"><a href="/"{" aria-current=page" if path == "/" else ""}>Najnovije</a>{nav}<a href="/sedmica/"{" aria-current=page" if path.startswith("/sedmica/") else ""}>Sedmica</a><a href="/teme/"{" aria-current=page" if path.startswith("/tema") else ""}>Teme</a></nav>
 <div class="tick"><div class="w"><strong>Upravo</strong><div class="run"><span>{e(tick)}</span></div></div></div>
</header>
<main>
{body}
</main>
{newsletter_block()}
<footer class="ft"><div class="w">
 <a class="logo" href="/">{e(cfg['name'].lower())}<b>.</b></a>
 <p>Vijesti iz Tuzlanskog kantona, BiH i regiona, sport te najvažnije promjene na mrežama, u AI-ju i tehnologiji. Vijesti pišemo svojim riječima i uvijek uz link na izvor.</p>
 <p class="fl"><a href="/feed.xml">RSS</a><a href="/pretraga/">Pretraga</a><a href="/sedmica/">Sedmica</a><a href="/teme/">Teme</a><a href="/o-nama/">O nama</a><a href="/impresum/">Impresum</a><a href="/privatnost/">Privatnost</a></p>
 <p class="sm">© {dt.date.today().year} {e(cfg['name'])} · Fotografije: izvori vijesti, Pixabay i Pexels</p>
</div></footer>
<script src="/assets/app.js?v={cfg['ver']}" defer></script>{'<script src="/assets/search.js?v=' + cfg['ver'] + '" defer></script>' if path == "/pretraga/" else ""}
</body>
</html>"""


def newsletter_block():
    return """<section class="jutro" id="jutro"><div class="w">
 <div><h2>Jutarnji pregled</h2><p>Najvažnije vijesti dana u vašem inboxu, za pet minuta čitanja. Svakog radnog dana ujutro.</p></div>
 <form class="nlf" action="/api/prijava" method="post">
  <label class="vh" for="nl-email">Email adresa</label>
  <input id="nl-email" name="email" type="email" required placeholder="Vaša email adresa" autocomplete="email">
  <button type="submit">Prijavite se</button>
  <label class="ok"><input type="checkbox" name="saglasnost" required> Slažem se da mi šaljete pregled. Odjava u svakom mailu. <a href="/privatnost/">Privatnost</a></label>
  <input class="vh" tabindex="-1" autocomplete="off" name="web" aria-hidden="true">
  <p class="msg" role="status"></p>
 </form>
</div></section>"""


def img_tag(a, imgs, cls="", big=False, eager=False):
    m = imgs.get(a["id"])
    if not m:
        return f'<div class="ph ph-{a["cat"]} {cls}" role="img" aria-label="{e(NAME[a["cat"]])}"><span>{e(NAME[a["cat"]])}</span></div>'
    src = "/img/" + (m["file"] if big else m["small"])
    load = "eager" if eager else "lazy"
    return f'<img class="{cls}" src="{e(src)}" alt="{e(m.get("alt", ""))}" loading="{load}" decoding="async">'


def tag(a):
    return f'<a class="tag t-{a["cat"]}" href="/kategorija/{a["cat"]}/">{e(NAME[a["cat"]])}</a>'


def card(a, imgs, size=""):
    return f"""<article class="card {size}">
 <a class="pic" href="/vijesti/{a['id']}/" tabindex="-1" aria-hidden="true">{img_tag(a, imgs, big=(size == 'wide'))}</a>
 <div class="tx">{tag(a)}<h3><a href="/vijesti/{a['id']}/">{e(a['t'])}</a></h3><p>{e(a['k'])}</p><div class="when">{dat(a['d'])} · {minutes(a)} min čitanja</div></div>
</article>"""


def hero(items, imgs):
    slides = "".join(f"""<article class="slide" id="s{i}" aria-roledescription="slajd" aria-label="{i + 1} od {len(items)}">
  <a class="hpic" href="/vijesti/{a['id']}/" tabindex="-1">{img_tag(a, imgs, big=True, eager=(i == 0))}</a>
  <div class="htx">{tag(a)}<h2 class="ht"><a href="/vijesti/{a['id']}/">{e(a['t'])}</a></h2><p>{e(a['k'])}</p><div class="when">{dat(a['d'])} · {minutes(a)} min čitanja</div></div>
 </article>""" for i, a in enumerate(items))
    dots = "".join(f'<button type="button" class="dot" data-i="{i}" aria-label="Vijest {i + 1}"></button>' for i in range(len(items)))
    return f"""<div class="w"><h1 class="vh">{e(items[0]['t'])}</h1><section class="hero" aria-roledescription="karusel" aria-label="Glavne vijesti">
 <div class="track">{slides}</div>
 <div class="hctl">{dots}</div>
</section></div>"""


def build(src, out, cfg, cache):
    data = json.load(open(src, encoding="utf8"))
    arts = [a for a in data.get("clanci", []) if valid(a)]
    arts.sort(key=lambda a: a["d"], reverse=True)
    for a in arts:
        a["s"] = [s for s in a.get("s", []) if isinstance(s, list) and len(s) == 2 and str(s[1]).startswith("https://")]
    allimgs = ensure_images(arts, cache)
    imgs = todays(allimgs, dt.date.today())
    news = [a for a in arts if a["cat"] != "vodici"] or arts
    cfg["ticker"] = "   ·   ".join(f"{a['t']}" for a in news[:8])
    for a in arts:
        a["_teme"] = topics(a)
    byid = {a["id"]: a for a in arts}
    pop = [(byid[i], n) for i, n in popular(cfg["db"]) if i in byid][:5]
    upd = data.get("azurirano") or (arts[0]["d"] if arts else dt.date.today().isoformat())

    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".ekran-", dir=os.path.dirname(os.path.abspath(out)))
    w = lambda p, s: (os.makedirs(os.path.dirname(os.path.join(tmp, p)), exist_ok=True), open(os.path.join(tmp, p), "w", encoding="utf8").write(s))
    shutil.copytree(os.path.join(TPL, "assets"), os.path.join(tmp, "assets"))
    letter = e(cfg["name"][:1].lower() or "e")
    w("assets/favicon.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#111318"/><text x="11" y="46" font-family="Arial,sans-serif" font-weight="800" font-size="40" fill="#fff">{letter}</text><circle cx="47" cy="43" r="5" fill="#e5372a"/></svg>')
    os.makedirs(os.path.join(tmp, "img"), exist_ok=True)
    for m in imgs.values():
        for f in (m["file"], m["small"]):  # samo današnje varijante idu na sajt
            p = os.path.join(cache, f)
            if os.path.exists(p):
                shutil.copy2(p, os.path.join(tmp, "img", f))

    def og(a):
        m = imgs.get(a["id"])
        return f"{cfg['url']}/img/{m['file']}" if m else None

    # naslovna
    lead = news[0] if news else None
    tops = news[:3]
    rest = [a for a in arts if a not in tops]
    side = "".join(f'<li><a href="/vijesti/{a["id"]}/"><span class="pt"><strong>{e(a["t"])}</strong><small>{e(NAME[a["cat"]])} · {dat(a["d"])}</small></span></a></li>' for a in ([a for a in arts if a.get("izbor")] or arts)[:5])
    secs = ""
    for k, v in CATS:
        items = [a for a in arts if a["cat"] == k][:4]
        if items:
            secs += f'<section class="sec w"><div class="sh"><h2>{e(v)}</h2><a href="/kategorija/{k}/">Sve iz kategorije</a></div><div class="grid g4">{"".join(card(a, imgs) for a in items)}</div></section>'
    tcount = {}
    for a in arts:
        for t in a["_teme"]:
            tcount[t] = tcount.get(t, 0) + 1
    chips = "".join(f'<a href="/tema/{k}/">{e(TOPIC_NAME[k])} <small>{n}</small></a>' for k, n in sorted(tcount.items(), key=lambda x: -x[1])[:14])
    popbox = (f'<div class="box"><h2>Najčitanije ove sedmice</h2><ol class="pick">' + "".join(f'<li><a href="/vijesti/{a["id"]}/"><span class="pt"><strong>{e(a["t"])}</strong><small>{e(NAME[a["cat"]])} · {dat(a["d"])}</small></span></a></li>' for a, _ in pop) + "</ol></div>") if len(pop) >= 3 else ""
    wk = sorted({week_key(a["d"]) for a in arts}, reverse=True)
    body = (hero(tops, imgs) if tops else "") + (f'<div class="w"><nav class="chips" aria-label="Popularne teme"><span>Teme:</span>{chips}</nav></div>' if chips else "") + f"""
<div class="w top2">
 <section><div class="sh"><h2>Najnovije</h2><span class="sm">Ažurirano {dat(upd)}</span></div>
  <div class="grid g2">{"".join(card(a, imgs) for a in rest[:8])}</div></section>
 <aside class="side">{popbox}<div class="box"><h2>Izbor urednika</h2><ol class="pick">{side}</ol></div>
  {f'<a class="box wk" href="/sedmica/"><small>Nedjeljni pregled</small><strong>Sedmica u 5 minuta</strong><span>{week_range(wk[0])}</span></a>' if wk else ""}
  <div class="box"><h2>Kako radimo</h2><p>Pratimo lokalne i regionalne redakcije, institucije, klubove i zvanične blogove kompanija. Pišemo svojim riječima i uz svaku vijest stavljamo link na izvor.</p></div></aside>
</div>{secs}"""
    w("index.html", page(cfg, f"{cfg['name']}: vijesti iz Tuzle, BiH, sporta i tehnologije",
                         "Vijesti iz Tuzlanskog kantona, BiH i regiona, sport, društvene mreže, AI i tehnologija, tri puta dnevno.", body, "/", og(lead) if lead else None))

    # kategorije
    for k, v in CATS:
        items = [a for a in arts if a["cat"] == k]
        b = f'<section class="sec w"><div class="sh"><h1 class="ch">{e(v)}</h1><span class="sm">{len(items)} tekst{"ova" if len(items) % 10 in (0, 5, 6, 7, 8, 9) or 11 <= len(items) % 100 <= 14 else ("a" if len(items) % 10 in (2, 3, 4) else "")}</span></div><div class="grid g3">{"".join(card(a, imgs) for a in items) or "<p>Još nema tekstova.</p>"}</div></section>'
        w(f"kategorija/{k}/index.html", page(cfg, f"{v} · {cfg['name']}", f"Najnovije vijesti iz kategorije {v}.", b, f"/kategorija/{k}/"))

    # članci
    for a in arts:
        m = imgs.get(a["id"])
        if m and m.get("orig"):
            credit = f'<figcaption>Foto: <a href="{e(m["page"])}" rel="noopener" target="_blank">{e(m["author"])}</a></figcaption>'
        elif m and m.get("author"):
            credit = f'<figcaption>Foto: <a href="{e(m["author_url"])}" rel="noopener">{e(m["author"])}</a> / <a href="{e(m["page"])}" rel="noopener">{e(m.get("src", "Pexels"))}</a></figcaption>'
        else:
            credit = ""
        rel = [x for x in arts if x["cat"] == a["cat"] and x is not a][:3] or [x for x in arts if x is not a][:3]
        srcs = ", ".join(f'<a href="{e(u)}" rel="noopener" target="_blank">{e(n)}</a>' for n, u in a["s"])
        url = f"{cfg['url']}/vijesti/{a['id']}/"
        enc = urllib.parse.quote(url, safe="")
        ld = json.dumps({"@context": "https://schema.org", "@type": "NewsArticle", "headline": a["t"], "description": a["k"],
                         "datePublished": a["d"], "inLanguage": "bs", "image": [og(a)] if og(a) else [],
                         "keywords": [TOPIC_NAME[t] for t in a["_teme"]], "mainEntityOfPage": f"{cfg['url']}/vijesti/{a['id']}/",
                         "author": {"@type": "Organization", "name": cfg["name"], "url": cfg["url"] + "/impresum/"},
                         "publisher": {"@type": "Organization", "name": cfg["name"], "logo": {"@type": "ImageObject", "url": cfg["url"] + "/assets/og.png"}}}, ensure_ascii=False).replace("<", "\\u003c")
        b = f"""<article class="art w">
 <div class="ahd">{tag(a)}<h1>{e(a['t'])}</h1><p class="dek">{e(a['k'])}</p><div class="when">{dat(a['d'])} · {minutes(a)} min čitanja · napisano našim riječima</div></div>
 <figure class="afig">{img_tag(a, imgs, big=True, eager=True)}{credit}</figure>
 <div class="abody">{f'<div class="ukr"><strong>Ukratko</strong><ul>{"".join(f"<li>{e(x)}</li>" for x in ukratko(a))}</ul></div>' if ukratko(a) else ""}{"".join(f"<p>{e(p)}</p>" for p in a["b"])}
  {f'<div class="znaci"><strong>Šta to znači za vas</strong><p>{e(a["z"])}</p></div>' if a.get("z") else ""}
  {f'<p class="src">Izvor{"i" if len(a["s"]) > 1 else ""}: {srcs}</p>' if srcs else ""}
  {('<p class="teme">Teme: ' + "".join(f'<a href="/tema/{t}/">{e(TOPIC_NAME[t])}</a>' for t in a["_teme"]) + "</p>") if a["_teme"] else ""}
  <div class="share"><span>Podijeli:</span>
   <a href="https://www.facebook.com/sharer/sharer.php?u={enc}" target="_blank" rel="noopener">Facebook</a>
   <a href="https://wa.me/?text={enc}" target="_blank" rel="noopener">WhatsApp</a>
   <a href="https://www.linkedin.com/sharing/share-offsite/?url={enc}" target="_blank" rel="noopener">LinkedIn</a>
   <button type="button" class="copy" data-url="{e(url)}">Kopiraj link</button></div>
 </div>
</article>
<section class="sec w"><div class="sh"><h2>Pročitajte i</h2></div><div class="grid g3">{"".join(card(x, imgs) for x in rel)}</div></section>"""
        w(f"vijesti/{a['id']}/index.html", page(cfg, f"{a['t']} · {cfg['name']}", a["k"], b, f"/vijesti/{a['id']}/", og(a),
                                                 f'<meta property="og:type" content="article"><script type="application/ld+json">{ld}</script>'))

    # teme
    tlist = sorted(tcount.items(), key=lambda x: (-x[1], TOPIC_NAME[x[0]]))
    for k, n in tlist:
        items = [a for a in arts if k in a["_teme"]]
        b = f'<section class="sec w"><div class="sh"><h1 class="ch">{e(TOPIC_NAME[k])}</h1><span class="sm">{n} tekst{"ova" if n % 10 in (0, 5, 6, 7, 8, 9) or 11 <= n % 100 <= 14 else ("a" if n % 10 in (2, 3, 4) else "")}</span></div><div class="grid g3">{"".join(card(a, imgs) for a in items)}</div></section>'
        w(f"tema/{k}/index.html", page(cfg, f"{TOPIC_NAME[k]}: vijesti · {cfg['name']}", f"Sve vijesti o temi {TOPIC_NAME[k]} na jednom mjestu.", b, f"/tema/{k}/"))
    tb = "".join(f'<a href="/tema/{k}/">{e(TOPIC_NAME[k])} <small>{n}</small></a>' for k, n in tlist)
    w("teme/index.html", page(cfg, f"Teme · {cfg['name']}", "Sve teme o kojima pišemo.", f'<section class="sec w"><div class="sh"><h1 class="ch">Teme</h1></div><nav class="chips big">{tb}</nav></section>', "/teme/"))

    # sedmični pregledi
    for i, key in enumerate(wk):
        items = [a for a in arts if week_key(a["d"]) == key]
        groups = ""
        for c, v in CATS:
            g = [a for a in items if a["cat"] == c]
            if g:
                groups += f'<h2>{e(v)}</h2><ul class="wlist">' + "".join(f'<li><a href="/vijesti/{a["id"]}/">{e(a["t"])}</a><p>{e(a["k"])}</p></li>' for a in g) + "</ul>"
        nxt = f'<a href="/sedmica/{wk[i - 1]}/">Novija sedmica →</a>' if i > 0 else ""
        prv = f'<a href="/sedmica/{wk[i + 1]}/">← Starija sedmica</a>' if i + 1 < len(wk) else ""
        b = f"""<article class="art w"><div class="ahd"><span class="tag t-vodici">Nedjeljni pregled</span><h1>Sedmica u 5 minuta</h1><p class="dek">{week_range(key)} Najvažnije vijesti sedmice ({len(items)}) na jednom mjestu.</p></div>
<div class="abody week">{groups}<p class="wnav">{prv}{nxt}</p></div></article>"""
        html_ = page(cfg, f"Sedmica u 5 minuta, {week_range(key)} · {cfg['name']}", f"Najvažnije vijesti sedmice {week_range(key)}", b, f"/sedmica/{key}/")
        w(f"sedmica/{key}/index.html", html_)
        if i == 0:
            w("sedmica/index.html", html_.replace(f'<link rel="canonical" href="{e(cfg["url"])}/sedmica/{key}/">', f'<link rel="canonical" href="{e(cfg["url"])}/sedmica/{key}/">'))

    # pretraga
    w("pretraga.json", json.dumps([{"u": f"/vijesti/{a['id']}/", "t": a["t"], "k": a["k"], "c": NAME[a["cat"]], "d": dat(a["d"]),
                                     "x": " ".join(a["b"] + [TOPIC_NAME[t] for t in a["_teme"]])} for a in arts], ensure_ascii=False))
    w("pretraga/index.html", page(cfg, f"Pretraga · {cfg['name']}", "Pretražite sve vijesti.", """<section class="sec w srch"><h1 class="ch">Pretraga</h1>
<form class="sbig" action="/pretraga/" method="get" role="search"><label class="vh" for="q">Pojam</label><input id="q" name="q" type="search" placeholder="npr. Instagram, ChatGPT, oglasi" autofocus autocomplete="off"><button type="submit">Traži</button></form>
<p class="sm" id="scount" role="status"></p><div id="sres" class="slist"></div><noscript><p>Pretraga radi uz uključen JavaScript.</p></noscript></section>""", "/pretraga/"))

    # statične stranice
    w("privatnost/index.html", page(cfg, f"Privatnost · {cfg['name']}", "Kako postupamo s vašim podacima.", f"""<article class="art w"><div class="ahd"><h1>Privatnost</h1></div><div class="abody">
<p>Kada se prijavite na jutarnji pregled, čuvamo samo vašu email adresu i vrijeme prijave. Adresu koristimo isključivo za slanje pregleda i ne dijelimo je s drugima.</p>
<p>Odjaviti se možete u svakom trenutku putem linka u mailu ili pisanjem na adresu redakcije. Nakon odjave vašu adresu brišemo.</p>
<p>Sajt ne koristi kolačiće. Za statistiku čitanosti brojimo samo koliko je puta otvorena koja stranica, po danima, bez IP adresa i bez ikakvog praćenja. Fontovi se učitavaju s Google Fonts servisa.</p></div></article>""", "/privatnost/"))
    w("o-nama/index.html", page(cfg, f"O nama · {cfg['name']}", f"Šta je {cfg['name']}.", f"""<article class="art w"><div class="ahd"><h1>O nama</h1></div><div class="abody">
<p>{e(cfg['name'])} tri puta dnevno donosi najvažnije vijesti iz Tuzlanskog kantona, BiH i regiona, sport te promjene na društvenim mrežama, u AI alatima i tehnologiji, kratko i na našem jeziku.</p>
<p>Svaku vijest pišemo svojim riječima i uz nju uvijek stavljamo link na originalni izvor. Ne prepisujemo i ne prevodimo tuđe tekstove.</p></div></article>""", "/o-nama/"))
    pub, mail, city = cfg.get("izdavac"), cfg.get("kontakt"), cfg.get("grad")
    lines = "".join(f"<li><strong>{k}:</strong> {v}</li>" for k, v in [("Izdavač", e(pub) if pub else ""), ("Sjedište", e(city) if city else ""),
                     ("Kontakt", f'<a href="mailto:{e(mail)}">{e(mail)}</a>' if mail else ""), ("Web", f'<a href="{e(cfg["url"])}/">{e(cfg["url"].split("//")[-1])}</a>')] if v)
    w("impresum/index.html", page(cfg, f"Impresum · {cfg['name']}", f"Ko stoji iza portala {cfg['name']} i kako radimo.", f"""<article class="art w"><div class="ahd"><h1>Impresum i pravila uređivanja</h1></div><div class="abody">
<h2>Impresum</h2><ul class="imp"><li><strong>Naziv:</strong> {e(cfg['name'])}, informativni portal: Tuzlanski kanton, BiH i region, sport, društvene mreže, AI i tehnologija</li>{lines}</ul>
<h2>Kako nastaju vijesti</h2>
<p>Za lokalne vijesti, BiH, region i sport pratimo saopćenja institucija, klubova i saveza te lokalne i regionalne redakcije. Za mreže, AI i tehnologiju pratimo zvanične blogove kompanija i provjerene tehnološke redakcije. Vijesti dopunjavamo tri puta dnevno.</p>
<p>Vijesti pripremamo uz pomoć AI alata. Svaki tekst je napisan našim riječima, ne prevodimo i ne prepisujemo tuđe članke, a uz svaku vijest stoji link na originalni izvor kako biste sve mogli sami provjeriti.</p>
<h2>Ispravke</h2>
<p>Ako primijetite grešku, javite nam{f' na <a href="mailto:{e(mail)}">{e(mail)}</a>' if mail else ""}. Ispravke objavljujemo u samom tekstu.</p>
<h2>Fotografije</h2>
<p>Uz vijest objavljujemo glavnu sliku s originalnog izvora (najčešće zvaničnog bloga ili saopćenja kompanije), uz naziv izvora i link na njega. Autorska prava na te slike pripadaju njihovim vlasnicima. Kada izvor nema odgovarajuću sliku, koristimo ilustrativne fotografije s Pixabaya i Pexelsa, uz navedenog autora. Ako ste vlasnik slike i želite da je uklonimo, javite nam se.</p>
<h2>Statistika</h2>
<p>Brojimo samo koliko je puta neka stranica otvorena, po danima. Ne koristimo kolačiće, ne čuvamo IP adrese i ne pratimo vas između stranica ili sajtova.</p>
</div></article>""", "/impresum/"))
    w("statistika/index.html", page(cfg, f"Statistika · {cfg['name']}", "Čitanost portala.", """<section class="sec w stat"><h1 class="ch">Statistika čitanosti</h1>
<form id="stf" class="sbig" autocomplete="on"><input type="text" name="username" value="ekran" autocomplete="username" class="vh" tabindex="-1" aria-hidden="true">
<label class="vh" for="stp">Lozinka</label><input id="stp" name="password" type="password" placeholder="Lozinka" autocomplete="current-password" required>
<label class="vh" for="std">Period</label><select id="std"><option value="1">Danas</option><option value="7" selected>7 dana</option><option value="30">30 dana</option><option value="90">90 dana</option><option value="365">Godina</option></select>
<button type="submit">Prikaži</button></form>
<p class="sm" id="stm" role="status"></p><div id="sto"></div>
<p class="sm">Brojimo samo koliko je puta otvorena koja stranica, po danima. Isti čitalac koji otvori istu stranicu više puta u istoj sesiji broji se jednom. Botovi se uglavnom ne broje.</p>
<script src="/assets/stats.js?v=""" + cfg["ver"] + """" defer></script></section>""", "/statistika/", None, '<meta name="robots" content="noindex,nofollow">'))
    w("odjava/index.html", page(cfg, f"Odjava · {cfg['name']}", "Odjava s jutarnjeg pregleda.", """<section class="sec w"><h1 class="ch">Odjava s jutarnjeg pregleda</h1>
<p id="odm" role="status">Odjavljujem vas...</p><p><a href="/">Nazad na naslovnu</a></p>
<script>(function(){var q=new URLSearchParams(location.search),m=document.getElementById("odm");
if(!q.get("e")||!q.get("t")){m.textContent="Link za odjavu nije potpun.";return;}
fetch("/api/prijava",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({odjava:q.get("e"),t:q.get("t")})})
.then(function(r){return r.json().then(function(d){m.textContent=r.ok?"Odjavljeni ste. Vašu adresu smo obrisali i više vam nećemo slati pregled.":(d.greska||"Odjava nije uspjela.");});})
.catch(function(){m.textContent="Server trenutno nije dostupan. Pokušajte ponovo malo kasnije.";});})();</script></section>""", "/odjava/", None, '<meta name="robots" content="noindex,nofollow">'))
    w("404.html", page(cfg, f"Stranica nije pronađena · {cfg['name']}", "Stranica nije pronađena.", '<section class="sec w"><h1 class="ch">Ova stranica ne postoji</h1><p><a href="/">Nazad na naslovnu</a></p></section>', "/404"))

    # RSS, sitemap, robots
    items = "".join(f"""<item><title>{e(a['t'])}</title><link>{cfg['url']}/vijesti/{a['id']}/</link><guid>{cfg['url']}/vijesti/{a['id']}/</guid><pubDate>{format_datetime(dt.datetime.fromisoformat(a['d'] + 'T07:00:00+01:00'))}</pubDate><description>{e(a['k'])}</description></item>""" for a in arts[:30])
    w("feed.xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{e(cfg["name"])}</title><link>{cfg["url"]}/</link><description>Vijesti iz Tuzle, BiH, sporta i tehnologije</description><language>bs</language>{items}</channel></rss>')
    urls = (["/", "/teme/", "/sedmica/", "/impresum/"] + [f"/kategorija/{k}/" for k, _ in CATS] + [f"/vijesti/{a['id']}/" for a in arts]
            + [f"/tema/{k}/" for k, _ in tlist] + [f"/sedmica/{k}/" for k in wk])
    w("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{cfg['url']}{u}</loc></url>" for u in urls) + "</urlset>")
    w("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {cfg['url']}/sitemap.xml\n")

    # atomska zamjena
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    old = out + ".old"
    if os.path.exists(old):
        shutil.rmtree(old)
    if os.path.exists(out):
        os.rename(out, old)
    os.rename(tmp, out)
    os.chmod(out, 0o755)
    if os.path.exists(old):
        shutil.rmtree(old)
    print(f"Sajt izgrađen: {len(arts)} članaka, {len(imgs)} slika -> {out}")


if __name__ == "__main__":
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(ROOT, "site", "news.json"))
    ap.add_argument("--out", default="/var/www/ekran")
    ap.add_argument("--cache", default=os.environ.get("CACHE_DIR", "/var/lib/ekran/images"))
    args = ap.parse_args()
    cfg = {"url": os.environ.get("SITE_URL", "https://example.com").rstrip("/"), "name": os.environ.get("SITE_NAME", "Ekran"),
           "ver": dt.datetime.now().strftime("%Y%m%d%H%M"), "db": os.environ.get("DB_PATH", "/var/lib/ekran/prijave.db"),
           "izdavac": os.environ.get("IZDAVAC", ""), "kontakt": os.environ.get("KONTAKT_EMAIL", ""), "grad": os.environ.get("GRAD", "")}
    build(args.src, args.out, cfg, args.cache)
