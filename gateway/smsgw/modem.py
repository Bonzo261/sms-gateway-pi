"""Modem-backends.

ModemManagerBackend praat met ModemManager (mmcli + busctl). ModemManager regelt
de AT-commando's, SIM-pincode en het samenvoegen van lange (meerdelige) sms'jes.
SimulatorBackend is er om de gateway zonder hardware te testen.
"""
import json
import logging
import subprocess
import threading
import time
from datetime import datetime

log = logging.getLogger("modem")

MM = "org.freedesktop.ModemManager1"


def _run(cmd, timeout=30):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        lines = (p.stderr or p.stdout or "").strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"{cmd[0]} gaf foutcode {p.returncode}")
    return p.stdout


def _json(cmd, timeout=30):
    return json.loads(_run(cmd, timeout) or "{}")


def _ts_ms(value):
    """ModemManager-tijdstempel (ISO 8601) naar ms; valt terug op nu."""
    if value and value != "--":
        try:
            return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            pass
    return int(time.time() * 1000)


def _clean(v):
    return None if v in (None, "--", "") else v


class ModemManagerBackend:
    name = "modemmanager"

    def __init__(self, sim_pin=""):
        self.sim_pin = sim_pin
        self.path = None
        self._last_enable_try = 0

    # ----- modem vinden en klaarzetten -----
    def _find(self):
        lst = _json(["mmcli", "-L", "-J"]).get("modem-list", [])
        self.path = lst[0] if lst else None
        return self.path

    def status(self):
        st = {"present": False, "backend": self.name}
        try:
            if not self.path and not self._find():
                st["error"] = "Geen modem gevonden"
                return st
            try:
                m = _json(["mmcli", "-m", self.path, "-J"]).get("modem", {})
            except RuntimeError:
                self.path = None  # modem is verdwenen (reset/herstart)
                if not self._find():
                    st["error"] = "Geen modem gevonden"
                    return st
                m = _json(["mmcli", "-m", self.path, "-J"]).get("modem", {})
            g, gpp = m.get("generic", {}), m.get("3gpp", {})
            sq = g.get("signal-quality", {})
            st.update({
                "present": True,
                "path": self.path,
                "state": _clean(g.get("state")),
                "failed_reason": _clean(g.get("state-failed-reason")),
                "manufacturer": _clean(g.get("manufacturer")),
                "model": _clean(g.get("model")),
                "revision": _clean(g.get("revision")),
                "signal": int(sq.get("value") or 0) if str(sq.get("value", "")).isdigit() else 0,
                "access_tech": ", ".join(t for t in g.get("access-technologies", []) if t != "--"),
                "own_numbers": [n for n in g.get("own-numbers", []) if n != "--"],
                "imei": _clean(gpp.get("imei")) or _clean(g.get("equipment-identifier")),
                "operator": _clean(gpp.get("operator-name")),
                "registration": _clean(gpp.get("registration-state")),
                "sim": _clean(g.get("sim")),
                "unlock_required": _clean(g.get("unlock-required")),
                # bv. ["ttyUSB0 (at)", "usb0 (net)"] -> netwerkinterface van de modem
                "net_iface": next((p.split(" ")[0] for p in g.get("ports", []) if p.endswith("(net)")), None),
            })
            self._ensure_ready(st)
        except Exception as e:  # mmcli ontbreekt, D-Bus fout, ...
            st["error"] = str(e)
        return st

    def _ensure_ready(self, st):
        """Zet de modem aan (en vul de pincode in) zodat sms ontvangen werkt."""
        if time.time() - self._last_enable_try < 30:
            return
        state = st.get("state")
        try:
            if state == "locked" and self.sim_pin and st.get("sim"):
                self._last_enable_try = time.time()
                log.info("SIM-pincode invullen")
                _run(["mmcli", "-i", st["sim"], f"--pin={self.sim_pin}"])
            elif state == "disabled":
                self._last_enable_try = time.time()
                log.info("Modem inschakelen")
                _run(["mmcli", "-m", self.path, "-e"], timeout=60)
        except Exception as e:
            log.warning("Modem klaarzetten mislukt: %s", e)

    # ----- sms -----
    def fetch_received(self):
        """Geeft volledig ontvangen sms'jes terug: [(id, nummer, tekst, ts_ms)]."""
        if not self.path:
            return []
        paths = _json(["mmcli", "-m", self.path, "--messaging-list-sms", "-J"]).get("modem.messaging.sms", [])
        out = []
        for p in paths:
            try:
                s = _json(["mmcli", "-s", p, "-J"]).get("sms", {})
            except RuntimeError:
                continue
            props, content = s.get("properties", {}), s.get("content", {})
            if props.get("pdu-type") not in ("deliver", "cdma-deliver"):
                continue
            if props.get("state") != "received":  # 'receiving' = nog niet alle delen binnen
                continue
            text = content.get("text")
            if text in (None, "--"):
                text = ""
            out.append((p, _clean(content.get("number")) or "onbekend", text, _ts_ms(props.get("timestamp"))))
        return out

    def delete(self, sms_id):
        if self.path:
            _run(["mmcli", "-m", self.path, f"--messaging-delete-sms={sms_id}"])

    def send(self, number, text):
        if not self.path and not self._find():
            raise RuntimeError("Geen modem gevonden")
        # busctl i.p.v. mmcli: zo geven aanhalingstekens/komma's in de tekst geen problemen.
        out = _run(["busctl", "--timeout=60", "call", MM, self.path, MM + ".Modem.Messaging", "Create",
                    "a{sv}", "2", "number", "s", number, "text", "s", text])
        sms_path = out.strip().split(" ", 1)[1].strip().strip('"')
        try:
            _run(["busctl", "--timeout=120", "call", MM, sms_path, MM + ".Sms", "Send"], timeout=130)
        finally:
            try:
                _run(["busctl", "call", MM, self.path, MM + ".Modem.Messaging", "Delete", "o", sms_path])
            except Exception:
                pass

    def restart(self):
        """Herstart ModemManager (en daarmee de modem-detectie)."""
        self.path = None
        _run(["systemctl", "restart", "ModemManager"], timeout=60)


class SimulatorBackend:
    """Nep-modem voor testen: sms'jes 'ontvang' je via de webinterface/API."""
    name = "simulator"

    def __init__(self, *_a, **_k):
        self.inbox = []
        self.sent = []
        self.lock = threading.Lock()
        self.n = 0

    def status(self):
        return {"present": True, "backend": self.name, "state": "registered", "manufacturer": "Simulator",
                "model": "Virtuele Cat.1-modem", "revision": "sim-1", "signal": 72, "access_tech": "lte",
                "own_numbers": ["+31600000000"], "imei": "000000000000000", "operator": "Sim Mobiel",
                "registration": "home"}

    def inject(self, number, text):
        with self.lock:
            self.n += 1
            self.inbox.append((f"sim/{self.n}", number, text, int(time.time() * 1000)))

    def fetch_received(self):
        with self.lock:
            return list(self.inbox)

    def delete(self, sms_id):
        with self.lock:
            self.inbox = [m for m in self.inbox if m[0] != sms_id]

    def send(self, number, text):
        time.sleep(0.5)
        if "FAIL" in text:
            raise RuntimeError("Gesimuleerde verzendfout")
        self.sent.append((number, text))

    def restart(self):
        pass
