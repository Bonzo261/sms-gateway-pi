#!/bin/bash
# Richt het systeem in. Verwacht de bestanden in /opt/sms-gateway.
# Wordt gebruikt door install.sh en door de image-build (in een chroot).
set -euo pipefail
APP=/opt/sms-gateway
id smsgw >/dev/null 2>&1 || useradd --system --home-dir /var/lib/sms-gateway --shell /usr/sbin/nologin smsgw
# Toegang tot seriële poorten (voor diagnose / toekomstige directe AT-modus)
usermod -aG dialout smsgw || true

install -m 0644 "$APP/system/sms-gateway.service" /etc/systemd/system/sms-gateway.service
install -m 0644 "$APP/system/sms-gateway-update.service" /etc/systemd/system/sms-gateway-update.service
install -d -m 0755 /etc/polkit-1/rules.d
install -m 0644 "$APP/system/50-sms-gateway.rules" /etc/polkit-1/rules.d/50-sms-gateway.rules
install -d /etc/systemd/system.conf.d /etc/systemd/journald.conf.d
install -m 0644 "$APP/system/watchdog.conf" /etc/systemd/system.conf.d/50-watchdog.conf
install -m 0644 "$APP/system/journald.conf" /etc/systemd/journald.conf.d/50-sms-gateway.conf
install -d /etc/NetworkManager/conf.d
install -m 0644 "$APP/system/50-sms-gateway-connectivity.conf" /etc/NetworkManager/conf.d/50-sms-gateway-connectivity.conf
install -m 0755 "$APP/system/sms-gateway-doctor" /usr/local/bin/sms-gateway-doctor

chown -R root:root "$APP"
systemctl enable ModemManager.service sms-gateway.service
systemctl enable avahi-daemon.service 2>/dev/null || true
