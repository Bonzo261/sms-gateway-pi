#!/bin/bash -e
# De workflow kopieert gateway/ en system/ naar files/ vóór de build.
install -d "${ROOTFS_DIR}/opt/sms-gateway"
cp -r files/gateway files/system "${ROOTFS_DIR}/opt/sms-gateway/"
find "${ROOTFS_DIR}/opt/sms-gateway" -name '__pycache__' -prune -exec rm -rf {} +
on_chroot << CHROOT
bash /opt/sms-gateway/system/setup.sh
CHROOT
