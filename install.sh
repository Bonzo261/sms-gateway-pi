#!/bin/bash
# Installeert de SMS Gateway op Raspberry Pi OS Lite (Bookworm of Trixie).
# Gebruik (vanuit deze map):  sudo ./install.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Start met sudo: sudo ./install.sh"; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/sms-gateway

PKGS="python3 modemmanager network-manager usbutils avahi-daemon"
if dpkg-query -W -f='${Status}\n' $PKGS polkitd 2>/dev/null | grep -vq "install ok installed" \
   || [ "$(dpkg-query -W -f='${Status}\n' $PKGS polkitd 2>/dev/null | wc -l)" -lt 6 ]; then
echo "==> Pakketten installeren"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 modemmanager network-manager usbutils avahi-daemon polkitd 2>/dev/null \
  || DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 modemmanager network-manager usbutils avahi-daemon policykit-1
else
echo "==> Pakketten zijn al aanwezig"
fi

echo "==> Bestanden kopiëren naar $APP"
install -d "$APP"
rm -rf "$APP/gateway" "$APP/system"
cp -r "$SRC/gateway" "$SRC/system" "$APP/"
find "$APP" -name '__pycache__' -prune -exec rm -rf {} +
echo "${SMSGW_VERSION:-$(git -C "$SRC" rev-parse HEAD 2>/dev/null || echo onbekend)}" > "$APP/VERSION"

echo "==> Systeem inrichten"
bash "$APP/system/setup.sh"
systemctl daemon-reload
systemctl restart polkit 2>/dev/null || true
systemctl reload NetworkManager 2>/dev/null || true
if [ -n "${SMSGW_UPDATE:-}" ]; then
  systemctl restart sms-gateway   # bij een update de modemverbinding met rust laten
  echo "==> Bijgewerkt"; exit 0
fi
systemctl restart ModemManager sms-gateway

IP=$(hostname -I | awk '{print $1}')
cat <<MSG

  Klaar! Open de webinterface:
    http://$(hostname).local   of   http://${IP}
  Standaardwachtwoord: smsgateway  (wijzig dit direct)

  Diagnose:  sudo sms-gateway-doctor
  Logboek:   journalctl -u sms-gateway -f
  Let op: de hardware-watchdog wordt actief na de volgende herstart.
MSG
