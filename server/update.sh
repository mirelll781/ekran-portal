#!/usr/bin/env bash
# Povlači nove vijesti s GitHuba i ponovo gradi sajt kad ima promjena.
# Pokreće ga systemd timer (ekran-update.timer) svakih 10 minuta. Ručno: sudo -u ekran /opt/ekran/server/update.sh --force
set -euo pipefail
APP=/opt/ekran
OUT=/var/www/ekran/public
STAMP=/var/lib/ekran/built-commit
cd "$APP"
git fetch -q origin
BRANCH=$(git rev-parse --abbrev-ref origin/HEAD 2>/dev/null | sed 's#origin/##' || echo main)
git reset -q --hard "origin/${BRANCH:-main}"
HEAD="$(git rev-parse HEAD) $(date +%F-%H)"  # nova gradnja svaki sat (najčitanije) i svaki dan (smjena slika)
if [[ "${1:-}" == "--force" || ! -d "$OUT" || ! -f "$STAMP" || "$(cat "$STAMP")" != "$HEAD" ]]; then
  python3 "$APP/server/build.py" --out "$OUT"
  echo "$HEAD" > "$STAMP"
fi
python3 "$APP/server/social.py" || true  # objave na Telegram (ako je podešen)
