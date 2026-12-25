#!/usr/bin/env bash
# arpol-infra-push.sh — envoie à arpol.fr l'inventaire du serveur et l'état de ses services.
#
# Lecture seule : rien n'est modifié sur le serveur. Le script lance discover.sh (inventaire,
# même format que l'import manuel), relève l'état des services systemd et des conteneurs Docker
# demandés, puis pousse le tout en HTTPS avec le jeton créé dans la fiche du serveur (Odoo,
# onglet « Nightly Push »).
#
# Usage : arpol-infra-push.sh [--dry-run] [--sudo]
#   --dry-run  écrit le JSON dans $ARPOL_INFRA_OUT (ou stdout) sans l'envoyer
#   --sudo     lance discover.sh et les commandes root avec `sudo -n` (voir discover.sh --help)
#
# Configuration (/etc/arpol-infra-push.conf, mode 600, propriétaire root) :
#   ARPOL_INFRA_URL="https://arpol.fr/maintenance_infra/push"
#   ARPOL_INFRA_TOKEN="<jeton affiché une fois dans Odoo>"
#   ARPOL_INFRA_DISCOVER="/usr/local/share/arpol/discover.sh"   # copie de static/discover.sh
#   ARPOL_INFRA_SERVICES="nginx postgresql docker"             # unités systemd à surveiller
#   ARPOL_INFRA_CONTAINERS="^myc_odoo"                         # regex des conteneurs Docker (optionnel)
#
# Planification : chaque nuit à minuit, pour un envoi avant 5 h du matin (délai d'alerte).
#   - systemd (recommandé) : arpol-infra-push.service et arpol-infra-push.timer de ce dossier ;
#     vérifier avec `systemctl list-timers arpol-infra-push.timer`.
#   - ou cron, root : 0 0 * * * /usr/local/bin/arpol-infra-push.sh --sudo >>/var/log/arpol-infra-push.log 2>&1
#
# Le jeton n'est jamais affiché ni passé en argument (curl le lit dans un fichier temporaire).

set -euo pipefail

CONF="${ARPOL_INFRA_CONF:-/etc/arpol-infra-push.conf}"
DRY_RUN=0
SUDO=""
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --sudo) SUDO="--sudo" ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "argument inconnu : $arg" >&2; exit 2 ;;
  esac
done

if [ -r "$CONF" ]; then
  # shellcheck source=/dev/null
  . "$CONF"
fi
: "${ARPOL_INFRA_URL:=}" "${ARPOL_INFRA_TOKEN:=}" "${ARPOL_INFRA_SERVICES:=}" "${ARPOL_INFRA_CONTAINERS:=}"
: "${ARPOL_INFRA_DISCOVER:=/usr/local/share/arpol/discover.sh}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
chmod 700 "$WORK"

json_str() {  # chaîne JSON de $1 (guillemets et antislashs échappés, une ligne)
  local s=${1//\\/\\\\}
  s=${s//\"/\\\"}
  printf '"%s"' "$s"
}

# 1. inventaire : discover.sh, lecture seule
if [ ! -r "$ARPOL_INFRA_DISCOVER" ]; then
  echo "discover.sh introuvable : $ARPOL_INFRA_DISCOVER" >&2
  exit 1
fi
bash "$ARPOL_INFRA_DISCOVER" $SUDO > "$WORK/inventory.json"

# 2. services : unités systemd demandées et conteneurs Docker (état seulement)
services=()
if command -v systemctl >/dev/null 2>&1; then
  for unit in $ARPOL_INFRA_SERVICES; do
    state="$(systemctl show -p ActiveState --value "$unit" 2>/dev/null || true)"
    [ -n "$state" ] || state="unknown"
    services+=("{\"kind\":\"systemd\",\"name\":$(json_str "$unit"),\"state\":$(json_str "$state"),\"detail\":$(json_str "$(systemctl show -p SubState --value "$unit" 2>/dev/null || true)")}")
  done
fi
if [ -n "$ARPOL_INFRA_CONTAINERS" ] && command -v docker >/dev/null 2>&1; then
  DOCKER="docker"
  [ -n "$SUDO" ] && DOCKER="sudo -n docker"
  while IFS=$'\t' read -r name state; do
    [ -n "$name" ] || continue
    services+=("{\"kind\":\"docker\",\"name\":$(json_str "$name"),\"state\":$(json_str "$state")}")
  done < <($DOCKER ps -a --format '{{.Names}}	{{.State}}' 2>/dev/null | grep -E "$ARPOL_INFRA_CONTAINERS" || true)
fi
joined=""
for item in "${services[@]+"${services[@]}"}"; do
  joined="${joined:+$joined,}$item"
done

# 3. charge utile : {"inventory": <discover.sh>, "services": [...]}
payload="$WORK/payload.json"
{
  printf '{"inventory":'
  cat "$WORK/inventory.json"
  printf ',"services":[%s]}\n' "$joined"
} > "$payload"

if [ "$DRY_RUN" = 1 ]; then
  if [ -n "${ARPOL_INFRA_OUT:-}" ]; then
    cp "$payload" "$ARPOL_INFRA_OUT"
  else
    cat "$payload"
  fi
  exit 0
fi

# 4. envoi : le jeton passe par un fichier d'en-têtes (absent de la ligne de commande)
if [ -z "$ARPOL_INFRA_URL" ] || [ -z "$ARPOL_INFRA_TOKEN" ]; then
  echo "ARPOL_INFRA_URL et ARPOL_INFRA_TOKEN doivent être définis dans $CONF" >&2
  exit 1
fi
headers="$WORK/headers"
umask 077
printf 'header = "Authorization: Bearer %s"\nheader = "Content-Type: application/json"\n' \
  "$ARPOL_INFRA_TOKEN" > "$headers"
curl -fsS --max-time 300 --config "$headers" --data-binary "@$payload" "$ARPOL_INFRA_URL"
echo
