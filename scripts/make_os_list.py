"""Maakt os_list.json voor Raspberry Pi Imager (Repository JSON v4).

Daarmee biedt Imager bij het SMS Gateway-image de gewone instellingen aan
(hostnaam, gebruiker, wifi, SSH, Raspberry Pi Connect).
Gebruik: python3 make_os_list.py <image.img.xz> <download-url> <versie> <uitvoer.json>
"""
import datetime
import hashlib
import json
import lzma
import os
import sys

img, url, version, out = sys.argv[1:5]
dl_hash, ex_hash, ex_size = hashlib.sha256(), hashlib.sha256(), 0
with open(img, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        dl_hash.update(chunk)
with lzma.open(img, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        ex_hash.update(chunk)
        ex_size += len(chunk)

ICON = "https://raw.githubusercontent.com/Bonzo261/sms-gateway-pi/main/gateway/smsgw/web/icon-192.png"
data = {
    "imager": {
        "devices": [
            {"name": "Raspberry Pi Zero 2 W", "tags": ["pi3-64bit"], "default": True, "matching_type": "inclusive",
             "icon": "https://downloads.raspberrypi.com/imager/icons/RPi_Zero_2_W.png",
             "description": "Aanbevolen voor de SMS Gateway (met het Mcuzone 4G-bordje)"},
            {"name": "Raspberry Pi 3", "tags": ["pi3-64bit"], "default": False, "matching_type": "inclusive"},
            {"name": "Raspberry Pi 4", "tags": ["pi4-64bit"], "default": False, "matching_type": "inclusive"},
            {"name": "Raspberry Pi 5", "tags": ["pi5-64bit"], "default": False, "matching_type": "inclusive"},
        ]
    },
    "os_list": [{
        "name": f"SMS Gateway {version}",
        "description": "Sms-gateway voor SBL StemBureauLogistiek, op Raspberry Pi OS Lite (64-bit)",
        "icon": ICON,
        "url": url,
        "extract_size": ex_size,
        "extract_sha256": ex_hash.hexdigest(),
        "image_download_size": os.path.getsize(img),
        "image_download_sha256": dl_hash.hexdigest(),
        "release_date": datetime.date.today().isoformat(),
        "init_format": "cloudinit-rpi",
        "devices": ["pi3-64bit", "pi4-64bit", "pi5-64bit"],
        "capabilities": ["rpi_connect"],
    }],
}
with open(out, "w") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
print(json.dumps(data["os_list"][0], indent=2))
