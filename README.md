# Ekran: portal s vijestima o mrežama, AI-ju i tehnologiji

Adresa: https://ekranvijesti.online

Statički news portal: naslovna, kategorije, stranica za svaku vijest (s oznakama za lijep pregled na Facebooku, WhatsAppu i LinkedInu), RSS, sitemap, prave fotografije s Pixabaya i prijava na jutarnji pregled koja adrese čuva na vašem serveru.

## Kako radi

1. Svako jutro Claude (zakazani zadatak) istraži vijesti i upiše ih u `site/news.json` u ovom GitHub repozitoriju.
2. VPS svakih 10 minuta provjeri repozitorij. Kad ima promjena, preuzme novu fotografiju za svaku novu vijest s Pixabaya i ponovo izgradi sajt.
3. Nginx služi gotove HTML stranice, pa je sajt brz i jeftin za hosting.

## Šta vam treba

- VPS s Ubuntu ili Debian sistemom i root pristupom
- Domena čiji A zapis pokazuje na IP adresu VPS-a (ekranvijesti.online; `www` nije potreban)
- Otvoreni portovi 80 i 443 na VPS-u (i u firewallu provajdera)
- GitHub repozitorij s ovim fajlovima (može biti privatan)
- Besplatan Pixabay API ključ: prijavite se na pixabay.com i otvorite https://pixabay.com/api/docs/ – ključ piše na stranici (bez njega sajt radi, ali umjesto fotografija prikazuje obojene blokove)

## Postavljanje (oko 10 minuta)

Na VPS-u, kao root:

```bash
apt-get update && apt-get install -y git
git clone https://github.com/mirelll781/ekran-portal.git /tmp/portal
bash /tmp/portal/server/setup.sh ekranvijesti.online https://github.com/mirelll781/ekran-portal.git vas@email.com
```

Skripta će:

1. instalirati nginx, git, python3 i certbot,
2. napraviti korisnika `ekran` i foldere,
3. kod privatnog repozitorija (adresa `git@github.com:...`) ispisati **deploy ključ** koji dodajete na GitHubu (Settings > Deploy keys); javni repozitorij ga ne treba,
4. pitati za Pixabay ključ,
5. podesiti nginx, servis za prijave i provjeru novih vijesti svakih 10 minuta,
6. postaviti besplatni HTTPS certifikat.

Ako je repozitorij privatan, za prvi korak (`git clone` u /tmp) koristite zip s GitHuba ili `scp` s računara.

## Svakodnevne komande

| Šta | Komanda |
|---|---|
| Odmah povuci vijesti i izgradi sajt | `sudo -u ekran /opt/ekran/server/update.sh --force` |
| Lista prijavljenih na newsletter (CSV) | `sudo -u ekran python3 /opt/ekran/server/subscribe.py export > prijave.csv` |
| Obriši jednu adresu | `sudo -u ekran python3 /opt/ekran/server/subscribe.py remove adresa@primjer.com` |
| Statistika čitanosti (7 ili 30 dana) | `sudo -u ekran python3 /opt/ekran/server/subscribe.py statistika 30` |
| Promijeni ime portala ili domenu | uredite `/etc/ekran.env`, pa pokrenite update s `--force` |
| Zapisnik zadnjeg ažuriranja | `journalctl -u ekran-update -n 50` |

## Ime portala

Ime se piše na jednom mjestu: `SITE_NAME` u `/etc/ekran.env`. Logo, naslovi, ikonica i RSS se prave iz njega.

## Impresum

Podatke o izdavaču upišite u `/etc/ekran.env`: `IZDAVAC=`, `KONTAKT_EMAIL=` i `GRAD=`. Prikazuju se na `/impresum/` samo ako su upisani.

## Statistika

Sajt broji samo koliko je puta otvorena koja stranica, po danima (bez kolačića i bez IP adresa). Brojač koristi isti servis kao newsletter. Na naslovnoj se iz toga pravi „Najčitanije ove sedmice“ (kad ima dovoljno podataka), a sajt se zbog toga osvježava svaki sat.

## Telegram kanal

Svaka nova vijest se sama objavi na Telegram kanalu (naslov, sažetak, tri tačke i link sa slikom).

1. U Telegramu napravite javni kanal, npr. `@ekranvijesti`.
2. Otvorite `@BotFather`, pošaljite `/newbot` i dobićete token bota.
3. U kanalu dodajte bota kao administratora s pravom objavljivanja poruka.
4. Na serveru u `/etc/ekran.env` upišite `TELEGRAM_TOKEN=...` i `TELEGRAM_CHAT=@ekranvijesti`.
5. Proba: `sudo -u ekran python3 /opt/ekran/server/social.py test`

Pri prvom pokretanju postojeće vijesti se ne objavljuju, nego samo nove (iz posljednja 3 dana, najviše 5 odjednom).

## Facebook stranica

Nove vijesti se objavljuju i na Facebook stranicu (tekst i link, Facebook sam povuče sliku). Povezivanje: napravite Meta aplikaciju na developers.facebook.com, u Graph API Exploreru generišite korisnički token s dozvolama `pages_show_list`, `pages_manage_posts` i `pages_read_engagement`, pa na serveru pokrenite `sudo python3 /opt/ekran/server/social.py facebook`. Skripta sama napravi trajni token stranice i upiše ga u `/etc/ekran.env`.

## Newsletter

Forma na sajtu sprema adrese u `/var/lib/ekran/prijave.db` (SQLite). Jutarnji pregled šalje `server/newsletter.py` preko SMTP-a (npr. Brevo):

```
sudo python3 /opt/ekran/server/newsletter.py podesi          # SMTP podaci u /etc/ekran.env
sudo systemctl restart ekran-prijava                           # linkovi za odjavu
sudo -u ekran python3 /opt/ekran/server/newsletter.py test vasa@adresa.com
sudo cp /opt/ekran/server/ekran-newsletter.service /opt/ekran/server/ekran-newsletter.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now ekran-newsletter.timer
```

Radnim danima od 7:30 do 9:30 (sarajevsko vrijeme) timer svakih 15 minuta provjerava jesu li današnje vijesti na sajtu i tada jednom pošalje mail s vijestima koje još nisu bile u newsletteru. Odjava je jednim klikom (link u mailu i zaglavlje List-Unsubscribe) i briše adresu iz baze.

## Format vijesti (`site/news.json`)

```json
{"azurirano":"2026-12-20","newsletter":"","clanci":[{
  "id":"kratki-id","cat":"mreze|ai|tehnologija|alati|vodici","d":"2026-12-20",
  "t":"Naslov","k":"Sažetak","b":["Paragraf 1","Paragraf 2"],
  "z":"Šta to znači za vas","s":[["Izvor","https://..."]],
  "u":["Ukratko 1","Ukratko 2","Ukratko 3"],
  "slika":"engleski pojmovi za pretragu fotografija","izbor":true
}]}
```

Teme (Instagram, AI agenti, Google…) se prepoznaju automatski iz teksta; polje `"teme":["instagram","eu"]` ih može zadati ručno.

## Ako ključ za slike dodate kasnije

Upišite ga u `/etc/ekran.env` (`PIXABAY_KEY=...`), pa pokrenite `sudo -u ekran /opt/ekran/server/update.sh --force`.
