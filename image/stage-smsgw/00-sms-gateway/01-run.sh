#!/bin/bash -e
# De workflow kopieert gateway/ en system/ naar files/ vóór de build.
install -d "${ROOTFS_DIR}/opt/sms-gateway"
cp -r files/gateway files/system "${ROOTFS_DIR}/opt/sms-gateway/"
cp files/VERSION "${ROOTFS_DIR}/opt/sms-gateway/VERSION"
find "${ROOTFS_DIR}/opt/sms-gateway" -name '__pycache__' -prune -exec rm -rf {} +
on_chroot << CHROOT
bash /opt/sms-gateway/system/setup.sh
# Tijdzone hier i.p.v. in de action (die accepteert alleen canonieke zonenamen)
ln -sf /usr/share/zoneinfo/Europe/Amsterdam /etc/localtime
echo Europe/Amsterdam > /etc/timezone
CHROOT
