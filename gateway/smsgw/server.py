"""Webserver: webinterface, beheer-API (sessie) en verstuur-API (API-sleutel)."""
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import core, update, wifi

log = logging.getLogger("web")
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
SESSION_TTL = 7 * 86400
DEFAULT_PASSWORD = "smsgateway"


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"


def check_pw(pw, stored):
    try:
        salt, _ = stored.split("$", 1)
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(hash_pw(pw, salt), stored)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


class App:
    def __init__(self, gw: core.Gateway):
        self.gw = gw
        self.db = gw.db
        self.sessions = {}
        self.login_fails = {}
        self.lock = threading.Lock()
        if not self.db.get("password_hash"):
            self.db.set("password_hash", hash_pw(DEFAULT_PASSWORD))
            self.db.set("password_is_default", True)
        if not self.db.get("api_key"):
            self.db.set("api_key", "sgw_" + secrets.token_urlsafe(24))

    # ---------- sessies ----------
    def new_session(self):
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[tok] = time.time() + SESSION_TTL
        return tok

    def valid_session(self, tok):
        with self.lock:
            exp = self.sessions.get(tok or "")
            if exp and exp > time.time():
                return True
            self.sessions.pop(tok or "", None)
            return False

    def throttle(self, ip):
        fails = [t for t in self.login_fails.get(ip, []) if t > time.time() - 300]
        self.login_fails[ip] = fails
        if len(fails) >= 8:
            raise ApiError(429, "Te veel mislukte pogingen, probeer het over een paar minuten opnieuw")


def make_handler(app: App):
    gw, db = app.gw, app.db

    class Handler(BaseHTTPRequestHandler):
        server_version = "SMSGateway"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.address_string(), fmt % args)

        # ---------- hulpfuncties ----------
        def send(self, status, body=b"", ctype="application/json; charset=utf-8", headers=None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def json(self, obj, status=200, headers=None):
            self.send(status, json.dumps(obj, ensure_ascii=False).encode(), headers=headers)

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ApiError(413, "Verzoek te groot")
            raw = self.rfile.read(n) if n else b""
            if not raw:
                return {}
            ctype = self.headers.get("Content-Type", "")
            if "application/x-www-form-urlencoded" in ctype:
                return {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                raise ApiError(400, "Ongeldige JSON")
            if not isinstance(data, dict):
                raise ApiError(400, "JSON-object verwacht")
            return data

        def cookie(self, name):
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return c[name].value if name in c else None

        def authed(self):
            return app.valid_session(self.cookie("sgw_session"))

        def require_auth(self):
            if not self.authed():
                raise ApiError(401, "Niet ingelogd")
            # CSRF-bescherming: wijzigende verzoeken moeten van de eigen pagina komen.
            if self.command in ("POST", "PUT", "DELETE") and self.headers.get("X-Requested-With") != "sgw":
                raise ApiError(403, "Ongeldig verzoek")

        def require_api_key(self):
            auth = self.headers.get("Authorization", "")
            key = auth[7:].strip() if auth.lower().startswith("bearer ") else self.headers.get("X-API-Key", "")
            if not key or not hmac.compare_digest(key, db.get("api_key") or ""):
                raise ApiError(401, "Ongeldige API-sleutel")

        # ---------- routing ----------
        def do_GET(self):
            self.dispatch("GET")

        def do_HEAD(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

        def do_PUT(self):
            self.dispatch("PUT")

        def do_DELETE(self):
            self.dispatch("DELETE")

        def dispatch(self, method):
            url = urlparse(self.path)
            path, qs = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if path.startswith("/api/"):
                    return self.api(method, path, qs)
                if method != "GET":
                    raise ApiError(405, "Methode niet toegestaan")
                return self.static(path)
            except ApiError as e:
                self.json({"ok": False, "error": e.msg}, e.status)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                log.exception("Fout bij %s %s", method, path)
                self.json({"ok": False, "error": f"Interne fout: {e}"}, 500)

        def static(self, path):
            if path in ("", "/"):
                path = "/index.html"
            full = os.path.realpath(os.path.join(WEB_DIR, path.lstrip("/")))
            if not full.startswith(os.path.realpath(WEB_DIR) + os.sep) or not os.path.isfile(full):
                full = os.path.join(WEB_DIR, "index.html")  # single-page app
            with open(full, "rb") as f:
                data = f.read()
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self.send(200, data, ctype, {"Cache-Control": "no-cache"})

        # ---------- API ----------
        def api(self, method, path, qs):
            # --- openbaar / API-sleutel ---
            if path == "/api/v1/health" and method == "GET":
                st = gw.modem_status
                return self.json({"ok": True, "modem": bool(st.get("present")), "state": st.get("state"),
                                  "signal": st.get("signal"), "version": core.VERSION})
            if path == "/api/v1/send" and method == "POST":
                if not gw.setting("send_api_enabled"):
                    raise ApiError(403, "Verstuur-API staat uit")
                self.require_api_key()
                b = self.body()
                to = b.get("to") or b.get("number") or b.get("nummer")
                text = b.get("message") or b.get("text") or b.get("tekst")
                recipients = to if isinstance(to, list) else [to]
                if not recipients or not all(isinstance(r, str) and r for r in recipients) or not isinstance(text, str):
                    raise ApiError(400, "Velden 'to' en 'message' zijn verplicht")
                if len(recipients) > 100:
                    raise ApiError(400, "Maximaal 100 ontvangers per verzoek")
                try:
                    ids = [gw.queue_outgoing(r, text, source="api") for r in recipients]
                except ValueError as e:
                    raise ApiError(400, str(e))
                return self.json({"ok": True, "id": ids[0] if len(ids) == 1 else ids, "status": "queued"}, 202)
            if path.startswith("/api/v1/messages/") and method == "GET":
                self.require_api_key()
                m = db.message(self._id(path))
                if not m or m["direction"] != "out":
                    raise ApiError(404, "Niet gevonden")
                return self.json({"ok": True, "id": m["id"], "to": m["number"], "status": m["status"],
                                  "error": m["error"]})

            # --- inloggen ---
            if path == "/api/login" and method == "POST":
                ip = self.client_address[0]
                app.throttle(ip)
                b = self.body()
                if not check_pw(str(b.get("password", "")), db.get("password_hash")):
                    app.login_fails.setdefault(ip, []).append(time.time())
                    time.sleep(0.7)
                    raise ApiError(401, "Onjuist wachtwoord")
                tok = app.new_session()
                return self.json({"ok": True}, headers={
                    "Set-Cookie": f"sgw_session={tok}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL}"})
            if path == "/api/logout" and method == "POST":
                with app.lock:
                    app.sessions.pop(self.cookie("sgw_session") or "", None)
                return self.json({"ok": True}, headers={"Set-Cookie": "sgw_session=; Path=/; Max-Age=0"})
            if path == "/api/me" and method == "GET":
                return self.json({"ok": True, "authenticated": self.authed(),
                                  "default_password": bool(db.get("password_is_default")),
                                  "device_name": gw.setting("device_name")})

            # --- alles hieronder: ingelogd ---
            self.require_auth()

            if path == "/api/status" and method == "GET":
                return self.json({"ok": True, **gw.status()})

            # berichten
            if path == "/api/messages" and method == "GET":
                limit = max(1, min(200, int(qs.get("limit", 50))))
                rows, total = db.messages(qs.get("direction"), qs.get("q", ""), limit, int(qs.get("offset", 0)))
                return self.json({"ok": True, "items": rows, "total": total})
            m = re.fullmatch(r"/api/messages/(\d+)(/retry)?", path)
            if m:
                mid = int(m.group(1))
                msg = db.message(mid)
                if not msg:
                    raise ApiError(404, "Bericht niet gevonden")
                if method == "GET" and not m.group(2):
                    return self.json({"ok": True, "item": msg})
                if method == "DELETE" and not m.group(2):
                    db.delete_message(mid)
                    return self.json({"ok": True})
                if method == "POST" and m.group(2):
                    if msg["direction"] == "out":
                        db.set_message_status(mid, "queued")
                        gw.wake_sender.set()
                        return self.json({"ok": True, "info": "Opnieuw in de wachtrij gezet"})
                    db.retry_failed(mid)
                    n = 0
                    if not msg["deliveries"]:
                        n = gw.route(mid, msg["number"], msg["text"], msg["ts"], bool(msg["test"]))
                    return self.json({"ok": True, "info": f"Opnieuw doorsturen gestart ({n} nieuwe regel(s))" if n
                                      else "Mislukte afleveringen worden opnieuw geprobeerd"})

            # versturen
            if path == "/api/send" and method == "POST":
                b = self.body()
                try:
                    mid = gw.queue_outgoing(str(b.get("to", "")), str(b.get("message", "")), "web")
                except ValueError as e:
                    raise ApiError(400, str(e))
                return self.json({"ok": True, "id": mid})

            # regels
            if path == "/api/rules" and method == "GET":
                return self.json({"ok": True, "items": db.rules(), "types": core.RULE_TYPES,
                                  "placeholders": core.PLACEHOLDERS})
            if path == "/api/rules/validate" and method == "POST":
                err = core.validate_template(str(self.body().get("template", "")))
                return self.json({"ok": err is None, "error": err})
            if path == "/api/rules/reorder" and method == "POST":
                for i, rid in enumerate(self.body().get("ids", [])):
                    db.run("UPDATE rules SET position=? WHERE id=?", (i, rid))
                return self.json({"ok": True})
            if path == "/api/rules" and method == "POST":
                return self.json({"ok": True, "item": db.save_rule(self.clean_rule(self.body()))})
            m = re.fullmatch(r"/api/rules/([\w-]+)(/test)?", path)
            if m:
                rule = db.rule(m.group(1))
                if not rule:
                    raise ApiError(404, "Regel niet gevonden")
                if method == "PUT" and not m.group(2):
                    b = self.clean_rule({**rule, **self.body(), "id": rule["id"]})
                    return self.json({"ok": True, "item": db.save_rule(b)})
                if method == "DELETE" and not m.group(2):
                    db.delete_rule(rule["id"])
                    return self.json({"ok": True})
                if method == "POST" and m.group(2):
                    payload = gw.payload("+31600000000", "Testbericht van SMS Gateway", core.now_ms(), rule, True)
                    try:
                        code, body = core.post_json(rule["url"], payload, rule["header_name"], rule["header_value"],
                                                    timeout=15)
                        ok = 200 <= code < 300
                        info = f"HTTP {code}" + (f" – {body[:160]}" if body and not ok else "")
                    except Exception as e:
                        ok, info = False, f"{type(e).__name__}: {e}"
                    return self.json({"ok": ok, "info": info, "payload": payload})

            # instellingen
            if path == "/api/settings" and method == "GET":
                s = gw.settings()
                s["api_key"] = db.get("api_key")
                s["sim_pin"] = "••••" if s.get("sim_pin") else ""
                return self.json({"ok": True, "settings": s})
            if path == "/api/settings" and method == "PUT":
                b = self.body()
                for k, default in gw.DEFAULTS.items():
                    if k not in b:
                        continue
                    v = b[k]
                    if k == "sim_pin":
                        if v == "••••":
                            continue
                        v = str(v).strip()
                        if v and not re.fullmatch(r"\d{4,8}", v):
                            raise ApiError(400, "Pincode moet 4 tot 8 cijfers zijn")
                    elif isinstance(default, bool):
                        v = bool(v)
                    elif isinstance(default, int):
                        try:
                            v = int(v)
                        except (TypeError, ValueError):
                            raise ApiError(400, f"Ongeldige waarde voor {k}")
                        if k == "heartbeat_interval" and not 1 <= v <= 1440:
                            raise ApiError(400, "Interval moet tussen 1 en 1440 minuten liggen")
                        if k == "keep_days" and not 1 <= v <= 3650:
                            raise ApiError(400, "Bewaartermijn moet tussen 1 en 3650 dagen liggen")
                    else:
                        v = str(v).strip()
                    if k == "portal_url" and v and not re.match(r"^https?://", v):
                        raise ApiError(400, "Portaal-URL moet met http:// of https:// beginnen")
                    if k == "heartbeat_url" and v and not re.match(r"^https?://", v):
                        raise ApiError(400, "Heartbeat-URL moet met http:// of https:// beginnen")
                    db.set(k, v)
                if "lte_backup" in b or "lte_apn" in b:
                    gw.wake_network.set()
                return self.json({"ok": True})
            if path == "/api/settings/password" and method == "POST":
                b = self.body()
                if not check_pw(str(b.get("current", "")), db.get("password_hash")):
                    raise ApiError(400, "Huidig wachtwoord klopt niet")
                new = str(b.get("new", ""))
                if len(new) < 8:
                    raise ApiError(400, "Nieuw wachtwoord moet minstens 8 tekens hebben")
                db.set("password_hash", hash_pw(new))
                db.set("password_is_default", False)
                return self.json({"ok": True})
            if path == "/api/settings/apikey" and method == "POST":
                key = "sgw_" + secrets.token_urlsafe(24)
                db.set("api_key", key)
                return self.json({"ok": True, "api_key": key})
            if path == "/api/heartbeat/test" and method == "POST":
                try:
                    return self.json({"ok": True, **gw.send_heartbeat()})
                except ValueError as e:
                    raise ApiError(400, str(e))
            if path == "/api/modem/restart" and method == "POST":
                try:
                    gw.modem.restart()
                except Exception as e:
                    raise ApiError(500, f"Herstart mislukt: {e}")
                return self.json({"ok": True})
            # wifi
            if path.startswith("/api/wifi"):
                try:
                    if path == "/api/wifi" and method == "GET":
                        return self.json({"ok": True, **wifi.status()})
                    if path == "/api/wifi/scan" and method == "POST":
                        return self.json({"ok": True, "networks": wifi.scan()})
                    if path == "/api/wifi/connect" and method == "POST":
                        b = self.body()
                        st = wifi.connect(str(b.get("ssid", "")), str(b.get("password", "")), bool(b.get("hidden")))
                        return self.json({"ok": True, **st})
                    lte_ifaces = tuple(x for x in (gw.modem_status.get("net_iface"),
                                                   (gw.network.get("lte_iface") if gw.network else None)) if x)
                    if path == "/api/wifi/forget" and method == "POST":
                        b = self.body()
                        wifi.forget(str(b.get("name", "")), self.client_address[0], bool(b.get("confirm")), lte_ifaces)
                        return self.json({"ok": True})
                    if path == "/api/wifi/radio" and method == "POST":
                        b = self.body()
                        wifi.set_radio(bool(b.get("on")), self.client_address[0], bool(b.get("confirm")), lte_ifaces)
                        return self.json({"ok": True})
                except wifi.NeedsConfirm as e:
                    return self.json({"ok": False, "needs_confirm": True, "error": str(e)}, 409)
                except wifi.WifiError as e:
                    raise ApiError(400, str(e))

            # software-update
            if path.startswith("/api/update"):
                try:
                    if path == "/api/update" and method == "GET":
                        return self.json({"ok": True, **update.status()})
                    if path == "/api/update/check" and method == "POST":
                        return self.json({"ok": True, **update.check()})
                    if path == "/api/update/start" and method == "POST":
                        update.start()
                        return self.json({"ok": True})
                    if path == "/api/update/log" and method == "GET":
                        return self.json({"ok": True, "log": update.log_tail()})
                except update.UpdateError as e:
                    raise ApiError(400, str(e))

            if path == "/api/simulate" and method == "POST":
                if gw.modem.name != "simulator":
                    raise ApiError(400, "Alleen beschikbaar in simulatormodus")
                b = self.body()
                gw.modem.inject(str(b.get("from") or "+31612345678"), str(b.get("message") or "Hallo"))
                return self.json({"ok": True})

            raise ApiError(404, "Onbekend API-pad")

        def _id(self, path):
            try:
                return int(path.rstrip("/").rsplit("/", 1)[1])
            except ValueError:
                raise ApiError(404, "Niet gevonden")

        def clean_rule(self, b):
            t = b.get("type", "ALL")
            if t not in core.RULE_TYPES:
                raise ApiError(400, "Onbekend regeltype")
            url = str(b.get("url", "")).strip()
            if not re.match(r"^https?://[^\s/]+", url):
                raise ApiError(400, "Geldige http(s)-URL nodig")
            if not str(b.get("name", "")).strip():
                raise ApiError(400, "Geef de regel een naam")
            if t != "ALL" and not str(b.get("value", "")).strip():
                raise ApiError(400, "Vul nummers/afzenders of woorden in")
            tpl = str(b.get("template", ""))
            err = core.validate_template(tpl)
            if err:
                raise ApiError(400, err)
            return {"id": b.get("id"), "name": str(b["name"]).strip(), "type": t,
                    "value": str(b.get("value", "")).strip(), "url": url,
                    "header_name": str(b.get("header_name", "")).strip(),
                    "header_value": str(b.get("header_value", "")),
                    "enabled": bool(b.get("enabled", True)), "template": tpl}

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def serve(gw, host, port):
    app = App(gw)
    httpd = Server((host, port), make_handler(app))
    httpd.daemon_threads = True
    log.info("Webinterface op http://%s:%d", host or "0.0.0.0", port)
    httpd.serve_forever()
