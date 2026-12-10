"""De gateway zelf: sms ophalen, regels toepassen, webhooks afleveren, heartbeat."""
import json
import logging
import os
import platform
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import lte, update, wifi
from .db import DB, now_ms

log = logging.getLogger("gateway")

VERSION = "1.1.0"
MAX_ATTEMPTS = 20
RULE_TYPES = {"ALL": "Alle sms", "SENDER": "Van bepaald nummer / afzender", "KEYWORD": "Bevat bepaald woord"}
PLACEHOLDERS = ["message", "from", "timestamp", "received_at", "sim_slot", "subscription_id", "rule", "device", "test"]


def iso(ms):
    return datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- regels
def _values(rule):
    return [v.strip() for v in (rule.get("value") or "").split(",") if v.strip()]


def sender_matches(frm, pattern):
    """0612345678, +31 6 1234 5678 en 0031612345678 zijn gelijk (laatste 9 cijfers).
    Afzendernamen zoals 'ING' worden zonder hoofdlettergevoeligheid vergeleken."""
    a = "".join(c for c in frm if c.isdigit())
    b = "".join(c for c in pattern if c.isdigit())
    if len(a) >= 6 and len(b) >= 6:
        n = min(9, len(a), len(b))
        return a[-n:] == b[-n:]
    return frm.strip().lower() == pattern.strip().lower()


def rule_matches(rule, frm, body):
    if not rule.get("enabled") or not (rule.get("url") or "").strip():
        return False
    t = rule.get("type", "ALL")
    if t == "SENDER":
        return any(sender_matches(frm, v) for v in _values(rule))
    if t == "KEYWORD":
        low = body.lower()
        return any(v.lower() in low for v in _values(rule))
    return True


# ---------------------------------------------------------------- sjablonen
def render_template(template, values):
    out = template
    for k, v in values.items():
        if isinstance(v, bool):
            rep = "true" if v else "false"
        elif isinstance(v, (int, float)):
            rep = str(v)
        else:
            rep = json.dumps(str(v), ensure_ascii=False)[1:-1]
        out = out.replace("{{" + k + "}}", rep)
    return out


def validate_template(template):
    """None als het sjabloon geldige JSON oplevert, anders een foutmelding."""
    if not template.strip():
        return None
    sample = {"from": "+31612345678", "message": 'Test "met" quotes\nen enter', "timestamp": 1,
              "received_at": "2026-01-01T00:00:00+01:00", "subscription_id": 1, "sim_slot": 0,
              "rule": "test", "device": "gateway", "test": True}
    rendered = render_template(template, sample)
    m = re.search(r"\{\{(\w+)}}", rendered)
    if m:
        return "Onbekende placeholder: {{" + m.group(1) + "}}"
    try:
        v = json.loads(rendered)
    except json.JSONDecodeError as e:
        return f"Ongeldige JSON: {e.msg} (positie {e.pos})"
    if not isinstance(v, (dict, list)):
        return 'Sjabloon moet een JSON-object zijn, bv. {"tekst": "{{message}}"}'
    return None


# ---------------------------------------------------------------- systeeminfo
def cpu_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return round(int(f.read().strip()) / 1000, 1)
    except Exception:
        return None


def uptime_s():
    try:
        with open("/proc/uptime") as f:
            return int(float(f.read().split()[0]))
    except Exception:
        return None


def mem_info():
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.strip().split()[0])
        return {"total_mb": info["MemTotal"] // 1024, "available_mb": info["MemAvailable"] // 1024}
    except Exception:
        return None


def disk_info(path="/"):
    try:
        s = os.statvfs(path)
        return {"total_gb": round(s.f_blocks * s.f_frsize / 1e9, 1), "free_gb": round(s.f_bavail * s.f_frsize / 1e9, 1)}
    except Exception:
        return None


def ip_addresses():
    ips = []
    try:
        import subprocess
        out = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True, timeout=5).stdout
        for itf in json.loads(out or "[]"):
            if itf.get("ifname") == "lo":
                continue
            for a in itf.get("addr_info", []):
                ips.append({"iface": itf["ifname"], "ip": a.get("local")})
    except Exception:
        pass
    return ips


# ---------------------------------------------------------------- HTTP
def post_json(url, payload, header_name="", header_value="", timeout=20):
    req = urllib.request.Request(url, data=payload.encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("User-Agent", f"SMS-Gateway-Pi/{VERSION}")
    if header_name.strip():
        req.add_header(header_name.strip(), header_value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(2048)
            return r.status, ""
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read(300).decode("utf-8", "replace")
        except Exception:
            pass
        return e.code, body


# ---------------------------------------------------------------- gateway
class Gateway:
    DEFAULTS = {
        "device_name": socket.gethostname(),
        "forwarding_enabled": True,
        "heartbeat_enabled": False,
        "heartbeat_url": "",
        "heartbeat_interval": 15,
        "heartbeat_header_name": "",
        "heartbeat_header_value": "",
        "sim_pin": "",
        "keep_days": 90,
        "send_api_enabled": True,
        "lte_backup": True,
        "lte_apn": "",
        "portal_enabled": False,       # sms'jes versturen die een portaal in de wachtrij zet (bijv. SBL Logistiek Portaal)
        "portal_url": "",
        "portal_key": "",
    }

    def __init__(self, db: DB, backend):
        self.db = db
        self.modem = backend
        self.modem_status = {"present": False, "backend": backend.name}
        self.started = time.time()
        self.last_poll_ok = 0
        self.last_heartbeat = {"at": 0, "ok": None, "info": ""}
        self.no_modem_since = None
        self.seen = set()
        self.network = {}
        self.lte_state = {}
        self.wake_network = threading.Event()
        self.wifi_failsafe = wifi.Failsafe()
        self.stop = threading.Event()
        self.wake_sender = threading.Event()
        self.portal = {"at": 0, "ok": None, "info": ""}
        for k, v in self.DEFAULTS.items():
            if self.db.get(k) is None:
                self.db.set(k, v)

    def setting(self, k):
        v = self.db.get(k)
        return self.DEFAULTS.get(k) if v is None else v

    def settings(self):
        return {k: self.setting(k) for k in self.DEFAULTS}

    # ---- payload zoals de Android-app ----
    def payload(self, frm, body, ts, rule, test):
        values = {
            "from": frm, "message": body, "timestamp": ts, "received_at": iso(ts),
            "subscription_id": -1, "sim_slot": 0, "rule": rule.get("name", ""),
            "device": self.setting("device_name"), "test": test,
        }
        if (rule.get("template") or "").strip():
            return render_template(rule["template"], values)
        return json.dumps({"type": "sms", **values}, ensure_ascii=False)

    def route(self, message_id, frm, body, ts, test=False, only_rule=None):
        """Maakt afleveringen aan voor elke regel die matcht. Geeft het aantal terug."""
        rules = [only_rule] if only_rule else self.db.rules()
        n = 0
        for r in rules:
            if only_rule is None and not rule_matches(r, frm, body):
                continue
            self.db.add_delivery(message_id, "sms", r, r["url"], self.payload(frm, body, ts, r, test),
                                 r.get("header_name", ""), r.get("header_value", ""))
            n += 1
        return n

    def handle_incoming(self, frm, body, ts, test=False):
        mid = self.db.add_message("in", frm, body, ts, "received", test=test)
        n = self.route(mid, frm, body, ts, test) if self.setting("forwarding_enabled") else 0
        log.info("SMS van %s ontvangen (%d tekens) -> %d regel(s)", frm, len(body), n)
        return mid

    def queue_outgoing(self, number, text, source="web"):
        number = re.sub(r"[\s\-().]", "", number)
        if number.startswith("00"):
            number = "+" + number[2:]
        if not re.fullmatch(r"\+?\d{3,15}", number):
            raise ValueError("Ongeldig telefoonnummer")
        if not text.strip():
            raise ValueError("Bericht is leeg")
        if len(text) > 1530:
            raise ValueError("Bericht is te lang (max. 1530 tekens)")
        mid = self.db.add_message("out", number, text, now_ms(), "queued", source=source)
        self.wake_sender.set()
        return mid

    # ---- lussen ----
    def start(self):
        for target in (self._portal_loop, self._modem_loop, self._delivery_loop, self._heartbeat_loop, self._sender_loop,
                       self._housekeeping_loop, self._network_loop):
            threading.Thread(target=target, daemon=True, name=target.__name__).start()

    def _modem_loop(self):
        last_status = 0
        while not self.stop.is_set():
            try:
                if time.time() - last_status > 10:
                    self.modem.sim_pin = self.setting("sim_pin") if hasattr(self.modem, "sim_pin") else None
                    self.modem_status = self.modem.status()
                    last_status = time.time()
                    self._watchdog()
                for sms_id, frm, body, ts in self.modem.fetch_received():
                    if sms_id in self.seen:  # verwijderen eerder mislukt: niet dubbel doorsturen
                        continue
                    self.seen.add(sms_id)
                    self.handle_incoming(frm, body, ts)
                    try:
                        self.modem.delete(sms_id)
                    except Exception as e:
                        log.warning("Verwijderen van modem mislukt: %s", e)
                self.last_poll_ok = time.time()
            except Exception as e:
                log.debug("Modem-poll: %s", e)
            self.stop.wait(3)

    def _watchdog(self):
        """Geen bruikbare modem voor 10 minuten? Herstart ModemManager (max. 1x per 10 min)."""
        ok = self.modem_status.get("present") and self.modem_status.get("state") not in (None, "failed", "unknown")
        if ok:
            self.no_modem_since = None
            return
        if self.no_modem_since is None:
            self.no_modem_since = time.time()
        elif time.time() - self.no_modem_since > 600:
            log.warning("Modem al 10 minuten niet bruikbaar, ModemManager wordt herstart")
            self.no_modem_since = time.time()
            try:
                self.modem.restart()
                self.seen.clear()
            except Exception as e:
                log.warning("Herstart mislukt: %s", e)

    def _sender_loop(self):
        while not self.stop.is_set():
            msg = self.db.next_outgoing()
            if not msg:
                self.wake_sender.wait(5)
                self.wake_sender.clear()
                continue
            self.db.set_message_status(msg["id"], "sending")
            try:
                self.modem.send(msg["number"], msg["text"])
                self.db.set_message_status(msg["id"], "sent")
                log.info("SMS naar %s verstuurd", msg["number"])
            except Exception as e:
                self.db.set_message_status(msg["id"], "failed", str(e)[:300])
                log.warning("Versturen naar %s mislukt: %s", msg["number"], e)

    # ---- sms'jes uit de wachtrij van een portaal ----
    def _portal_request(self, url, key, payload=None, timeout=15):
        req = urllib.request.Request(url, method="POST" if payload is not None else "GET",
                                     data=None if payload is None else json.dumps(payload).encode("utf-8"))
        req.add_header("Authorization", "Bearer " + key)
        req.add_header("User-Agent", f"SMS-Gateway-Pi/{VERSION}")
        if payload is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(200_000).decode("utf-8") or "{}")

    def portal_poll(self, pending):
        """Meldt afgeronde sms'jes terug aan het portaal en haalt nieuwe op. `pending` = {lokaal id: portaal id}."""
        url, key = self.setting("portal_url").rstrip("/"), self.setting("portal_key")
        for lid, pid in list(pending.items()):
            m = self.db.message(lid)
            if m is None or m["status"] in ("sent", "failed"):
                st = "verstuurd" if m is not None and m["status"] == "sent" else "mislukt"
                self._portal_request(f"{url}/{pid}", key, {"status": st})
                del pending[lid]
        for b in self._portal_request(url, key).get("berichten", []):
            if b["id"] in pending.values():
                continue
            try:
                pending[self.queue_outgoing(str(b["aan"]), str(b["tekst"]), source="portaal")] = b["id"]
            except ValueError:
                self._portal_request(f"{url}/{b['id']}", key, {"status": "mislukt"})

    def _portal_loop(self):
        pending = {}
        try:  # na een herstart niet opnieuw versturen wat al in de wachtrij stond
            pending = {int(k): v for k, v in json.loads(self.db.get("portal_pending") or "{}").items()}
        except Exception:
            pass
        while not self.stop.is_set():
            if self.setting("portal_enabled") and self.setting("portal_url") and self.setting("portal_key"):
                try:
                    before = dict(pending)
                    self.portal_poll(pending)
                    self.portal = {"at": now_ms(), "ok": True, "info": ""}
                    if pending != before:
                        self.db.set("portal_pending", json.dumps(pending))
                except Exception as e:
                    self.portal = {"at": now_ms(), "ok": False, "info": f"{type(e).__name__}: {e}"[:200]}
                    log.debug("Portaal-wachtrij: %s", e)
            self.stop.wait(5)

    def _delivery_loop(self):
        while not self.stop.is_set():
            due = self.db.due_deliveries()
            if not due:
                self.stop.wait(1)
                continue
            for d in due:
                self._deliver(d)

    def _deliver(self, d):
        attempts = d["attempts"] + 1
        try:
            code, body = post_json(d["url"], d["payload"], d["header_name"], d["header_value"])
            if 200 <= code < 300:
                self.db.update_delivery(d["id"], status="ok", attempts=attempts, last_code=code, last_error="")
                return
            err = f"HTTP {code}" + (f": {body[:200]}" if body else "")
            if 400 <= code < 500 and code not in (408, 429):
                self.db.update_delivery(d["id"], status="failed", attempts=attempts, last_code=code,
                                        last_error=err + " (niet opnieuw geprobeerd)")
                return
        except Exception as e:
            code, err = 0, f"{type(e).__name__}: {e}"
        if d["kind"] == "heartbeat" or attempts >= MAX_ATTEMPTS:
            self.db.update_delivery(d["id"], status="failed", attempts=attempts, last_code=code, last_error=err)
        else:
            delay = min(30 * 2 ** (attempts - 1), 3600)  # 30s, 1m, 2m ... max 1 uur
            self.db.update_delivery(d["id"], attempts=attempts, last_code=code, last_error=err,
                                    next_try=now_ms() + delay * 1000)

    def heartbeat_payload(self):
        st, ms = self.modem_status, now_ms()
        return json.dumps({
            "type": "heartbeat", "timestamp": ms, "sent_at": iso(ms),
            "interval_minutes": int(self.setting("heartbeat_interval")),
            "device": self.setting("device_name"), "platform": "raspberry-pi",
            "os": platform.platform(), "version": VERSION,
            "forwarding_enabled": bool(self.setting("forwarding_enabled")),
            "active_rules": sum(1 for r in self.db.rules() if r["enabled"]),
            "sms_permission": bool(st.get("present")),
            "modem": {k: st.get(k) for k in ("present", "state", "signal", "operator", "registration", "access_tech")},
            "cpu_temp": cpu_temp(), "uptime_s": uptime_s(),
            "pending_deliveries": self.db.stats()["pending"],
        }, ensure_ascii=False)

    def send_heartbeat(self):
        url = (self.setting("heartbeat_url") or "").strip()
        if not url:
            raise ValueError("Geen heartbeat-URL ingesteld")
        try:
            code, body = post_json(url, self.heartbeat_payload(), self.setting("heartbeat_header_name"),
                                   self.setting("heartbeat_header_value"), timeout=15)
            ok = 200 <= code < 300
            info = f"HTTP {code}"
        except Exception as e:
            ok, info = False, f"{type(e).__name__}: {e}"
        self.last_heartbeat = {"at": now_ms(), "ok": ok, "info": info}
        return self.last_heartbeat

    def _heartbeat_loop(self):
        while not self.stop.is_set():
            if self.setting("heartbeat_enabled") and self.setting("heartbeat_url"):
                interval = max(1, int(self.setting("heartbeat_interval") or 15)) * 60_000
                if now_ms() - self.last_heartbeat["at"] >= interval:
                    self.send_heartbeat()
            self.stop.wait(10)

    def _network_loop(self):
        """Houdt de 4G-back-upverbinding in de gewenste stand (elke minuut, of direct na een wijziging)."""
        if self.modem.name == "simulator":
            return
        self.stop.wait(20)  # modem eerst laten opstarten
        while not self.stop.is_set():
            try:
                self.lte_state = lte.apply(bool(self.setting("lte_backup")), self.setting("lte_apn") or "",
                                           self.modem_status.get("net_iface"))
                self.network = lte.status(self.modem_status.get("net_iface"))
                lte_ifaces = tuple(x for x in (self.modem_status.get("net_iface"), self.network.get("lte_iface")) if x)
                if self.wifi_failsafe.check(lte_ifaces):
                    log.warning("Wifi stond 5 minuten uit zonder netwerkkabel; wifi is weer aangezet")
            except Exception as e:
                log.warning("Netwerkcontrole mislukt: %s", e)
            self.wake_network.wait(60)
            self.wake_network.clear()

    def network_status(self):
        if self.modem.name == "simulator":
            return {"via": "Ethernet", "connectivity": "full", "lte": {"enabled": bool(self.setting("lte_backup")),
                    "found": True, "mode": "nic", "device": "usb0"}, "lte_connected": True, "lte_bytes": 1_234_567}
        return {**self.network, "lte": self.lte_state}

    def _housekeeping_loop(self):
        while not self.stop.is_set():
            try:
                self.db.prune(int(self.setting("keep_days") or 90))
            except Exception as e:
                log.warning("Opruimen mislukt: %s", e)
            self.stop.wait(3600)

    # ---- status voor dashboard ----
    def status(self):
        return {
            "version": VERSION,
            "commit": update.current(),
            "device_name": self.setting("device_name"),
            "hostname": socket.gethostname(),
            "forwarding_enabled": bool(self.setting("forwarding_enabled")),
            "modem": self.modem_status,
            "stats": self.db.stats(),
            "active_rules": sum(1 for r in self.db.rules() if r["enabled"]),
            "network": self.network_status(),
            "portal": {**self.portal, "enabled": bool(self.setting("portal_enabled"))},
            "heartbeat": {**self.last_heartbeat, "enabled": bool(self.setting("heartbeat_enabled")),
                          "interval": self.setting("heartbeat_interval")},
            "system": {"cpu_temp": cpu_temp(), "uptime_s": uptime_s(), "memory": mem_info(),
                       "disk": disk_info(), "ips": ip_addresses(), "service_uptime_s": int(time.time() - self.started)},
        }
