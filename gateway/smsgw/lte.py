"""4G als back-up-internet via NetworkManager.

Een Cat.1-module kan zich op twee manieren aandienen:
  * als 'gsm'-apparaat in NetworkManager (via ModemManager) -> wij maken een
    gsm-verbinding 'sms-gateway-4g' aan met de APN;
  * als gewone netwerkkaart (RNDIS/ECM, bv. usb0/eth1) die zelf DHCP doet ->
    wij passen de bestaande verbinding van die kaart aan.
In beide gevallen krijgt de 4G-route een hoge metric (700), zodat Ethernet (100)
en wifi (600) voorrang hebben. NetworkManager's internetcheck (zie
system/50-sms-gateway-connectivity.conf) zorgt dat een verbinding zonder
internet een strafmetric krijgt, waardoor 4G het dan overneemt.
"""
import json
import logging
import subprocess

from .wifi import WifiError, _nmcli, _rows

log = logging.getLogger("lte")
CONN = "sms-gateway-4g"
METRIC = "700"
KIND = {"ethernet": "Ethernet", "wifi": "Wifi", "gsm": "4G", "lte": "4G"}


def _devices():
    return [dict(zip(("device", "type", "state", "connection"), r[:4]))
            for r in _rows(_nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device")) if len(r) >= 4]


def _ip_iface(dev):
    try:
        for r in _rows(_nmcli("-t", "-f", "GENERAL.IP-IFACE", "device", "show", dev)):
            if len(r) >= 2 and r[1]:
                return r[1]
    except WifiError:
        pass
    return dev


def _bytes(iface):
    try:
        with open(f"/sys/class/net/{iface}/statistics/rx_bytes") as f:
            rx = int(f.read())
        with open(f"/sys/class/net/{iface}/statistics/tx_bytes") as f:
            tx = int(f.read())
        return rx + tx
    except (OSError, ValueError):
        return None


def default_route():
    """Interface die nu het internetverkeer draagt (laagste metric)."""
    try:
        out = subprocess.run(["ip", "-j", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout
        routes = sorted(json.loads(out or "[]"), key=lambda r: r.get("metric", 0))
        return routes[0].get("dev") if routes else None
    except Exception:
        return None


def find(net_iface):
    """Zoekt het 4G-apparaat in NetworkManager. net_iface komt van ModemManager (bv. 'usb0')."""
    devs = _devices()
    gsm = next((d for d in devs if d["type"] == "gsm"), None)
    if gsm:
        return {"mode": "gsm", **gsm}
    if net_iface:
        d = next((d for d in devs if d["device"] == net_iface), None)
        if d:
            return {"mode": "nic", **d}
    return None


def apply(enabled, apn, net_iface):
    """Zorgt dat de 4G-verbinding (niet) als back-up actief is. Geeft status terug."""
    st = {"enabled": enabled, "found": False}
    try:
        dev = find(net_iface)
    except WifiError as e:
        return {**st, "error": str(e)}
    if not dev:
        st["error"] = "Geen 4G-netwerkapparaat gevonden" if enabled else None
        return st
    st.update(found=True, mode=dev["mode"], device=dev["device"])
    conn = dev["connection"] if dev["connection"] not in ("", "--") else None
    try:
        if dev["mode"] == "gsm":
            names = [r[0] for r in _rows(_nmcli("-t", "-f", "NAME,TYPE", "connection", "show")) if len(r) >= 2 and r[1] == "gsm"]
            if CONN not in names:
                if not enabled:
                    return st
                _nmcli("connection", "add", "type", "gsm", "ifname", "*", "con-name", CONN, "gsm.apn", apn or "",
                       "ipv4.route-metric", METRIC, "ipv6.route-metric", METRIC,
                       "connection.autoconnect", "yes", "connection.autoconnect-retries", "0")
                log.info("4G-verbinding aangemaakt")
            else:
                _nmcli("connection", "modify", CONN, "gsm.apn", apn or "", "ipv4.route-metric", METRIC,
                       "ipv6.route-metric", METRIC, "connection.autoconnect", "yes" if enabled else "no")
            conn = CONN
            if enabled and dev["state"] != "connected":
                _nmcli("connection", "up", CONN, timeout=90)
            elif not enabled and dev["state"] == "connected":
                _nmcli("connection", "down", CONN)
        else:
            if not conn:
                conn = next((r[0] for r in _rows(_nmcli("-t", "-f", "NAME,DEVICE", "connection", "show"))
                             if len(r) >= 2 and r[1] == dev["device"]), None)
            if conn:
                cur = _rows(_nmcli("-t", "-f", "ipv4.route-metric,connection.autoconnect", "connection", "show", conn))
                vals = {r[0]: r[1] for r in cur if len(r) >= 2}
                want_auto = "yes" if enabled else "no"
                if vals.get("ipv4.route-metric") != METRIC or vals.get("connection.autoconnect") != want_auto:
                    _nmcli("connection", "modify", conn, "ipv4.route-metric", METRIC, "ipv6.route-metric", METRIC,
                           "connection.autoconnect", want_auto)
                    if enabled:
                        _nmcli("device", "reapply", dev["device"])
            if enabled and dev["state"] != "connected":
                _nmcli("device", "connect", dev["device"], timeout=60)
            elif not enabled and dev["state"] == "connected":
                _nmcli("device", "disconnect", dev["device"])
    except WifiError as e:
        st["error"] = str(e)
    st["connection"] = conn
    return st


def status(net_iface):
    try:
        devs = _devices()
    except WifiError as e:
        return {"error": str(e)}
    route = default_route()
    lte = None
    try:
        lte = find(net_iface)
    except WifiError:
        pass
    lte_ifaces = set()
    if lte:
        lte_ifaces.add(lte["device"])
        lte_ifaces.add(_ip_iface(lte["device"]))
    via = None
    if route:
        if route in lte_ifaces:
            via = "4G"
        else:
            d = next((d for d in devs if d["device"] == route), None)
            via = KIND.get(d["type"], d["type"]) if d else route
    out = {"route_iface": route, "via": via, "lte_connected": bool(lte and lte["state"] == "connected")}
    if lte:
        iface = _ip_iface(lte["device"])
        out.update(lte_device=lte["device"], lte_iface=iface, lte_bytes=_bytes(iface))
    try:
        out["connectivity"] = _nmcli("networking", "connectivity").strip()  # full | limited | none | unknown
    except WifiError:
        pass
    return out
