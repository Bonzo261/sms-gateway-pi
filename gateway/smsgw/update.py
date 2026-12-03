"""Software-updates vanuit GitHub (zie system/update.sh, dat als root het echte werk doet)."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

REPO = os.environ.get("SMSGW_REPO", "Bonzo261/sms-gateway-pi")
BRANCH = "main"
APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # /opt/sms-gateway
STATE_FILE = "/var/lib/sms-gateway/update.json"
LOG_FILE = "/var/lib/sms-gateway/update.log"


class UpdateError(Exception):
    pass


def current():
    try:
        with open(os.path.join(APP_DIR, "VERSION")) as f:
            v = f.read().strip()
            return v if v and v != "onbekend" else None
    except OSError:
        return None


def _gh(path):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}",
                                 headers={"User-Agent": "sms-gateway", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise UpdateError("GitHub weigert tijdelijk (te veel verzoeken), probeer het later opnieuw")
        raise UpdateError(f"GitHub gaf HTTP {e.code}")
    except Exception as e:
        raise UpdateError(f"GitHub niet bereikbaar ({type(e).__name__})")


def _commit(c):
    return {"sha": c["sha"], "message": (c["commit"]["message"] or "").split("\n", 1)[0],
            "date": c["commit"]["committer"]["date"]}


def check():
    latest = _commit(_gh(f"commits/{BRANCH}"))
    cur = current()
    out = {"current": cur, "latest": latest, "update_available": cur != latest["sha"], "changes": []}
    if cur and cur != latest["sha"]:
        try:
            cmp = _gh(f"compare/{cur}...{latest['sha']}")
            out["changes"] = [_commit(c) for c in reversed(cmp.get("commits", []))][:20]
            out["ahead_by"] = cmp.get("ahead_by")
        except UpdateError:
            out["changes"] = [latest]
    elif not cur:
        out["changes"] = [latest]
    return out


def status():
    try:
        with open(STATE_FILE) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {"state": "idle"}
    if st.get("state") in ("queued", "running") and time.time() * 1000 - st.get("at", 0) > 25 * 60_000:
        st = {**st, "state": "failed", "message": "Update reageert niet meer"}
    return {**st, "current": current()}


def start():
    st = status()
    if st.get("state") in ("queued", "running"):
        raise UpdateError("Er loopt al een update")
    try:
        with open(STATE_FILE, "w") as f:
            json.dump({"state": "queued", "message": "Update wordt gestart", "at": int(time.time() * 1000)}, f)
    except OSError:
        pass
    p = subprocess.run(["systemctl", "start", "--no-block", "sms-gateway-update.service"],
                       capture_output=True, text=True, timeout=20)
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip().splitlines()
        raise UpdateError("Update kon niet starten: " + (msg[-1] if msg else f"code {p.returncode}"))


def log_tail(lines=40):
    try:
        with open(LOG_FILE, errors="replace") as f:
            return "".join(f.readlines()[-lines:])
    except OSError:
        return ""
