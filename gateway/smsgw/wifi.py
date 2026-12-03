"""Wifi beheren via NetworkManager (nmcli)."""
import re
import subprocess


class WifiError(Exception):
    pass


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


def forget(name):
    names = [s["name"] for s in status().get("saved", [])]
    if name not in names:
        raise WifiError("Onbekend wifi-netwerk")
    _nmcli("connection", "delete", "id", name)


def set_radio(on):
    _nmcli("radio", "wifi", "on" if on else "off")
