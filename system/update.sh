#!/bin/bash
# Werkt de SMS Gateway bij naar de nieuwste versie op GitHub (branch main).
# Wordt gestart door sms-gateway-update.service (knop in de webinterface) of handmatig:
#   sudo systemctl start sms-gateway-update
# Lukt de update niet, dan wordt de vorige versie automatisch teruggezet.
set -uo pipefail

# Draai vanaf een kopie: de map /opt/sms-gateway wordt tijdens de update vervangen.
if [ -z "${SMSGW_UPDATE_COPY:-}" ]; then
  cp "$0" /run/sms-gateway-update.sh
  SMSGW_UPDATE_COPY=1 exec bash /run/sms-gateway-update.sh "$@"
fi

REPO="${SMSGW_REPO:-Bonzo261/sms-gateway-pi}"
BRANCH="${SMSGW_BRANCH:-main}"
APP=/opt/sms-gateway
DATA=/var/lib/sms-gateway
STATE="$DATA/update.json"
LOG="$DATA/update.log"
TMP=$(mktemp -d /tmp/sms-gateway-update.XXXXXX)
trap 'rm -rf "$TMP"' EXIT
exec >"$LOG" 2>&1

state() {  # state <running|done|failed> <bericht> [versie]
  python3 -c 'import json,sys,time; json.dump({"state":sys.argv[1],"message":sys.argv[2],"version":sys.argv[3],"at":int(time.time()*1000)}, open(sys.argv[4],"w"), ensure_ascii=False)' \
    "$1" "$2" "${3:-}" "$STATE"
  chown smsgw:smsgw "$STATE" 2>/dev/null || true
  echo "[$(date '+%F %T')] $1: $2"
}

fetch() {  # fetch <url> <bestand>
  python3 - "$1" "$2" <<'PY'
import sys, urllib.request
req = urllib.request.Request(sys.argv[1], headers={"User-Agent": "sms-gateway-updater", "Accept": "application/vnd.github+json"})
with urllib.request.urlopen(req, timeout=60) as r, open(sys.argv[2], "wb") as f:
    f.write(r.read())
PY
}

healthy() {
  for _ in $(seq 1 ${SMSGW_HEALTH_TRIES:-30}); do
    sleep 3
    systemctl is-active --quiet sms-gateway || continue
    python3 -c 'import urllib.request,json,sys; sys.exit(0 if json.load(urllib.request.urlopen("http://127.0.0.1/api/v1/health", timeout=5)).get("ok") else 1)' 2>/dev/null && return 0
  done
  return 1
}

state running "Nieuwste versie opzoeken"
if ! fetch "https://api.github.com/repos/$REPO/commits/$BRANCH" "$TMP/commit.json"; then
  state failed "GitHub niet bereikbaar"; exit 1
fi
SHA=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$TMP/commit.json")
CUR=$(cat "$APP/VERSION" 2>/dev/null || echo onbekend)
if [ "$SHA" = "$CUR" ] && [ "${1:-}" != "--force" ]; then
  state done "Je hebt al de nieuwste versie" "$SHA"; exit 0
fi

state running "Versie ${SHA:0:7} downloaden" "$SHA"
if ! fetch "https://codeload.github.com/$REPO/tar.gz/$SHA" "$TMP/src.tar.gz" || ! tar -xzf "$TMP/src.tar.gz" -C "$TMP"; then
  state failed "Downloaden mislukt" "$SHA"; exit 1
fi
SRC=$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)
if [ ! -f "$SRC/install.sh" ] || [ ! -d "$SRC/gateway/smsgw" ]; then
  state failed "Download is onvolledig" "$SHA"; exit 1
fi

state running "Installeren (de webinterface is even weg)" "$SHA"
rm -rf "$APP.prev" && cp -a "$APP" "$APP.prev"
if SMSGW_VERSION="$SHA" SMSGW_UPDATE=1 bash "$SRC/install.sh" && healthy; then
  state done "Bijgewerkt naar versie ${SHA:0:7}" "$SHA"
  exit 0
fi

echo "Update mislukt, vorige versie terugzetten"
rm -rf "$APP" && mv "$APP.prev" "$APP"
bash "$APP/system/setup.sh"
systemctl daemon-reload
systemctl restart sms-gateway
state failed "Update mislukt, vorige versie teruggezet (zie update-log)" "$CUR"
exit 1
