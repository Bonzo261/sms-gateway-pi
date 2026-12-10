"""Wifi beheren via NetworkManager (nmcli)."""
import re
import subprocess


class WifiError(Exception):
    pass


class NeedsConfirm(WifiError):
    """De actie kan de verbinding met de gateway verbreken; eerst bevestigen."""


FAILSAFE_SECONDS = 300  # wifi vanzelf weer aan na 5 minuten zonder kabel


def _nmcli(*args, timeout=30):
    try:
        p = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise WifiError("NetworkManager (nmcli) is niet geïnstalleerd")
    except subprocess.TimeoutExpired:
        raise WifiError("Time-out: NetworkManager reageert niet")
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip().splitlines()
        msg = msg[-1] if msg else f"nmcli gaf foutcode {p.returncode}"
        raise WifiError(friendly(re.sub(r"^Error:\s*", "", msg)))
    return p.stdout


def friendly(msg):
    low = msg.lower()
    if "secrets were required" in low or "802-1x" in low or "psk" in low:
        return "Verbinden mislukt: wachtwoord onjuist"
    if "no network with ssid" in low:
        return "Netwerk niet gevonden (buiten bereik?)"
    if "not authorized" in low:
        return "Geen toestemming om de netwerkinstellingen te wijzigen (polkit)"
    if "timeout" in low or "timed out" in low:
        return "Verbinden duurde te lang"
    return msg


def _rows(out):
    """nmcli -t: velden gescheiden door ':', met '\\:' als ontsnapte dubbele punt."""
    rows = []
    for line in out.splitlines():
        if not line:
            continue
        parts = re.split(r"(?<!\\):", line)
        rows.append([p.replace("\\:", ":").replace("\\\\", "\\") for p in parts])
    return rows


def _device():
    for dev, typ, state, conn in (r[:4] for r in _rows(_nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"))
                                  if len(r) >= 4):
        if typ == "wifi":
            return {"device": dev, "state": state, "connection": conn if conn not in ("", "--") else None}
    return None


def status():
    try:
        dev = _device()
        radio = _nmcli("radio", "wifi").strip() == "enabled"
    except WifiError as e:
        return {"available": False, "error": str(e)}
    if not dev:
        return {"available": False, "error": "Geen wifi-adapter gevonden"}
    st = {"available": True, "radio": radio, **dev, "ssid": None, "signal": None, "ip": None}
    if dev["state"] == "connected":
        try:
            for r in _rows(_nmcli("-t", "-f", "IN-USE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no")):
                if len(r) >= 3 and r[0] == "*":
                    st["ssid"], st["signal"] = r[1], int(r[2] or 0)
                    break
            for r in _rows(_nmcli("-t", "-f", "IP4.ADDRESS", "device", "show", dev["device"])):
                if len(r) >= 2 and r[1]:
                    st["ip"] = r[1].split("/")[0]
                    break
        except WifiError:
            pass
    try:
        st["saved"] = [{"name": r[0], "autoconnect": r[2] == "yes"}
                       for r in _rows(_nmcli("-t", "-f", "NAME,TYPE,AUTOCONNECT", "connection", "show"))
                       if len(r) >= 3 and r[1] == "802-11-wireless"]
    except WifiError:
        st["saved"] = []
    return st


def scan():
    dev = _device()
    if not dev:
        raise WifiError("Geen wifi-adapter gevonden")
    out = _nmcli("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes", timeout=40)
    best = {}
    for r in _rows(out):
        if len(r) < 4 or not r[1]:
            continue  # verborgen netwerken zonder naam overslaan
        net = {"ssid": r[1], "signal": int(r[2] or 0), "secure": r[3] not in ("", "--"),
               "security": r[3] if r[3] != "--" else "", "in_use": r[0] == "*"}
        old = best.get(net["ssid"])
        if not old or net["in_use"] or (net["signal"] > old["signal"] and not old["in_use"]):
            best[net["ssid"]] = net
    return sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"]))


def connect(ssid, password="", hidden=False):
    ssid = (ssid or "").strip()
    if not ssid or len(ssid) > 32:
        raise WifiError("Ongeldige netwerknaam")
    if password and not 8 <= len(password) <= 63:
        raise WifiError("Een wifi-wachtwoord heeft 8 tot 63 tekens")
    try:
        _nmcli("radio", "wifi", "on")
    except WifiError:
        pass
    args = ["device", "wifi", "connect", ssid]
    if password:
        args += ["password", password]
    if hidden:
        args += ["hidden", "yes"]
    _nmcli(*args, timeout=60)
    return status()


def client_iface(ip):
    """Via welke netwerkaansluiting komt deze bezoeker binnen (bv. 'wlan0', 'eth0', 'lo')?"""
    try:
        out = subprocess.run(["ip", "-j", "route", "get", ip], capture_output=True, text=True, timeout=5).stdout
        import json
        routes = json.loads(out or "[]")
        return routes[0].get("dev") if routes else None
    except Exception:
        return None


def wired_up(exclude=()):
    """Is er een werkende kabelverbinding (de 4G-module telt niet mee)?"""
    try:
        return any(d["type"] == "ethernet" and d["state"] == "connected" and d["device"] not in exclude
                   for d in (dict(zip(("device", "type", "state"), r[:3]))
                             for r in _rows(_nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device")) if len(r) >= 3))
    except WifiError:
        return True  # bij twijfel niet ingrijpen


def _risk(client_ip, exclude, forget=False):
    """Geeft een waarschuwing terug als de actie de beheerder buitensluit, anders None."""
    dev = _device()
    via_wifi = bool(dev and client_ip and client_iface(client_ip) == dev["device"])
    cable = wired_up(exclude)
    back = ("Na 5 minuten zonder netwerkkabel zet de gateway de wifi vanzelf weer aan." if not forget else
            "Het netwerk is dan niet meer bekend; je moet het opnieuw instellen via een netwerkkabel.")
    if via_wifi and not cable:
        return ("Je bent via wifi met de gateway verbonden en er zit geen netwerkkabel in. "
                f"Daarna kun je de webinterface niet meer bereiken. {back} Toch doorgaan?")
    if via_wifi:
        return ("Je bent via wifi met de gateway verbonden; die verbinding valt nu weg. "
                "Via de netwerkkabel blijft de gateway bereikbaar. Toch doorgaan?")
    if not cable:
        return ("Er zit geen netwerkkabel in. Zonder wifi is de gateway alleen nog via 4G online en is de "
                f"webinterface niet bereikbaar. {back} Toch doorgaan?")
    return None


def forget(name, client_ip=None, confirm=False, exclude=()):
    st = status()
    if name not in [s["name"] for s in st.get("saved", [])]:
        raise WifiError("Onbekend wifi-netwerk")
    if not confirm and st.get("connection") == name:
        msg = _risk(client_ip, exclude, forget=True)
        if msg:
            raise NeedsConfirm(msg)
    _nmcli("connection", "delete", "id", name)


def set_radio(on, client_ip=None, confirm=False, exclude=()):
    if not on and not confirm:
        msg = _risk(client_ip, exclude)
        if msg:
            raise NeedsConfirm(msg)
    _nmcli("radio", "wifi", "on" if on else "off")


class Failsafe:
    """Zet de wifi weer aan als hij uit staat en er 5 minuten geen netwerkkabel is."""

    def __init__(self):
        self.since = None

    def check(self, exclude=(), now=None):
        import time
        now = now or time.time()
        try:
            radio_off = _nmcli("radio", "wifi").strip() != "enabled"
        except WifiError:
            return False
        if not radio_off or wired_up(exclude):
            self.since = None
            return False
        if self.since is None:
            self.since = now
            return False
        if now - self.since >= FAILSAFE_SECONDS:
            _nmcli("radio", "wifi", "on")
            self.since = None
            return True
        return False
