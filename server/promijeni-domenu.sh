#!/usr/bin/env bash
# Prebacuje portal na novu domenu; stara domena trajno preusmjerava (301) na novu.
# Upotreba: sudo bash /opt/ekran/server/promijeni-domenu.sh NOVA.DOMENA STARA.DOMENA tvoj@email.com
set -euo pipefail
NEW="${1:?Upiši novu domenu}"; OLD="${2:-}"; MAIL="${3:-}"
[[ $EUID -eq 0 ]] || { echo "Pokreni sa sudo."; exit 1; }

echo "== 1/5 Provjera DNS-a"
MYIP=$(curl -4 -s --max-time 10 https://ifconfig.me || true)
DNSIP=$(getent ahostsv4 "$NEW" | awk 'NR==1{print $1}' || true)
echo "Ovaj server: ${MYIP:-?}   $NEW pokazuje na: ${DNSIP:-ništa}"
if [[ -z "$DNSIP" || ( -n "$MYIP" && "$DNSIP" != "$MYIP" ) ]]; then
  echo "Domena još ne pokazuje na ovaj server. Sačekaj par minuta nakon izmjene DNS-a pa pokušaj ponovo."; exit 1
fi
NAMES="$NEW"
getent ahostsv4 "www.$NEW" >/dev/null && NAMES="$NEW www.$NEW"

echo "== 2/5 Nginx"
sed "s/DOMENA/$NAMES/" /opt/ekran/server/nginx-ekran.conf > /etc/nginx/sites-available/ekran
if [[ -n "$OLD" ]]; then
  cat > /etc/nginx/sites-available/ekran-stara <<CONF
server {
    listen 80;
    listen [::]:80;
    server_name $OLD;
    return 301 https://$NEW\$request_uri;
}
CONF
  ln -sf /etc/nginx/sites-available/ekran-stara /etc/nginx/sites-enabled/ekran-stara
fi
nginx -t && systemctl reload nginx

echo "== 3/5 Postavke"
sed -i "s|^SITE_URL=.*|SITE_URL=https://$NEW|" /etc/ekran.env
grep -q '^SITE_URL=' /etc/ekran.env || echo "SITE_URL=https://$NEW" >> /etc/ekran.env

echo "== 4/5 HTTPS"
ARGS=(--nginx --redirect --non-interactive --agree-tos)
for n in $NAMES; do ARGS+=(-d "$n"); done
if [[ -n "$MAIL" ]]; then ARGS+=(-m "$MAIL"); else ARGS+=(--register-unsafely-without-email); fi
certbot "${ARGS[@]}" || echo "Certifikat za $NEW nije postavljen. Pokušaj kasnije: sudo certbot --nginx -d $NEW"
if [[ -n "$OLD" ]]; then
  # i stara adresa preko https (ako certbot uspije); ako ne, http preusmjeravanje svejedno radi
  certbot --nginx --non-interactive --agree-tos --register-unsafely-without-email -d "$OLD" >/dev/null 2>&1 \
    && echo "Stara domena ima HTTPS i preusmjerava na novu." \
    || echo "Stara domena preusmjerava preko http (certifikat za nju trenutno nije moguć, to je u redu)."
fi

echo "== 5/5 Nova gradnja sajta"
sudo -u ekran /opt/ekran/server/update.sh --force
echo
echo "Gotovo! Otvori https://$NEW"
echo "Još: u developers.facebook.com (App settings -> Osnovno) promijeni domenu i linkove na $NEW."
