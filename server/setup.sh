#!/usr/bin/env bash
# Ekran: postavljanje na Ubuntu/Debian VPS.
# Upotreba (kao root):  bash setup.sh ekran.xubi.org https://github.com/mirelll781/ekran-portal.git tvoj@email.com
# (za privatni repozitorij koristi git@github.com:KORISNIK/REPO.git, skripta tada pravi deploy ključ)
set -euo pipefail
DOMAIN=${1:?"Upotreba: bash setup.sh domena.ba git@github.com:KORISNIK/ekran.git email@za-ssl.com"}
REPO=${2:?"Nedostaje adresa GitHub repozitorija (git@github.com:KORISNIK/ekran.git)"}
MAIL=${3:-}
[[ $EUID -eq 0 ]] || { echo "Pokreni kao root (sudo bash setup.sh ...)"; exit 1; }

echo "== 1/7 Instaliram pakete"
apt-get update -qq
apt-get install -y -qq nginx git python3 certbot python3-certbot-nginx >/dev/null

echo "== 2/7 Korisnik i folderi"
id ekran >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/ekran --shell /usr/sbin/nologin ekran
mkdir -p /var/lib/ekran/images /var/www/ekran
chown -R ekran:ekran /var/lib/ekran /var/www/ekran

if [[ "$REPO" == git@* ]]; then
  echo "== 3/7 Ključ za čitanje GitHub repozitorija"
  sudo -u ekran mkdir -p /home/ekran/.ssh
  [[ -f /home/ekran/.ssh/id_ed25519 ]] || sudo -u ekran ssh-keygen -q -t ed25519 -N "" -f /home/ekran/.ssh/id_ed25519 -C "ekran-vps"
  sudo -u ekran sh -c 'ssh-keyscan -t ed25519 github.com >> /home/ekran/.ssh/known_hosts 2>/dev/null'
  echo
  echo "Dodaj ovaj ključ na GitHubu: repozitorij > Settings > Deploy keys > Add deploy key (bez 'Allow write access'):"
  echo
  cat /home/ekran/.ssh/id_ed25519.pub
  echo
  read -r -p "Kad ga dodaš, pritisni Enter... " _
else
  echo "== 3/7 Javni repozitorij preko HTTPS-a: ključ nije potreban"
fi

echo "== 4/7 Preuzimam kod"
if [[ ! -d /opt/ekran/.git ]]; then
  mkdir -p /opt/ekran && chown ekran:ekran /opt/ekran
  sudo -u ekran git clone -q "$REPO" /opt/ekran
fi
chmod +x /opt/ekran/server/*.sh

echo "== 5/7 Postavke"
if [[ ! -f /etc/ekran.env ]]; then
  read -r -p "Pixabay API ključ (besplatan, pixabay.com/api/docs nakon prijave; Enter za preskok): " PB
  cat > /etc/ekran.env <<ENV
SITE_URL=https://$DOMAIN
SITE_NAME=Ekran
PIXABAY_KEY=$PB
PEXELS_KEY=
CACHE_DIR=/var/lib/ekran/images
# Impresum (prikazuje se na /impresum/ samo ako je upisano)
IZDAVAC=
KONTAKT_EMAIL=
GRAD=
# Telegram kanal (vidi README)
TELEGRAM_TOKEN=
TELEGRAM_CHAT=
ENV
  chown root:ekran /etc/ekran.env && chmod 640 /etc/ekran.env
fi

echo "== 6/7 Nginx i servisi"
NAMES="$DOMAIN"
getent hosts "www.$DOMAIN" >/dev/null && NAMES="$DOMAIN www.$DOMAIN"
sed "s/DOMENA/$NAMES/" /opt/ekran/server/nginx-ekran.conf > /etc/nginx/sites-available/ekran
ln -sf /etc/nginx/sites-available/ekran /etc/nginx/sites-enabled/ekran
cp /opt/ekran/server/ekran-prijava.service /opt/ekran/server/ekran-update.service /opt/ekran/server/ekran-update.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ekran-prijava.service ekran-update.timer
sudo -u ekran /opt/ekran/server/update.sh --force
nginx -t && systemctl reload nginx

echo "== 7/7 HTTPS certifikat"
CERT_ARGS=(--nginx --redirect --non-interactive --agree-tos)
for n in $NAMES; do CERT_ARGS+=(-d "$n"); done
if [[ -n "$MAIL" ]]; then CERT_ARGS+=(-m "$MAIL"); else CERT_ARGS+=(--register-unsafely-without-email); fi
certbot "${CERT_ARGS[@]}" || echo "Certifikat nije postavljen. Provjeri da domena pokazuje na ovaj server pa pokreni: certbot --nginx -d $DOMAIN"

echo
echo "Gotovo! Otvori https://$DOMAIN"
