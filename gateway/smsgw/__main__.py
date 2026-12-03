"""Start: python3 -m smsgw [--backend modemmanager|simulator] [--port 80] [--db pad]"""
import argparse
import logging
import os

from . import core, modem, server
from .db import DB


def main():
    p = argparse.ArgumentParser(description="SMS Gateway voor Raspberry Pi")
    p.add_argument("--backend", default=os.environ.get("SMSGW_BACKEND", "modemmanager"),
                   choices=["modemmanager", "simulator"])
    p.add_argument("--host", default=os.environ.get("SMSGW_HOST", ""))
    p.add_argument("--port", type=int, default=int(os.environ.get("SMSGW_PORT", "80")))
    p.add_argument("--db", default=os.environ.get("SMSGW_DB", "/var/lib/sms-gateway/gateway.db"))
    p.add_argument("--debug", action="store_true")
    a = p.parse_args()

    logging.basicConfig(level=logging.DEBUG if a.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    db = DB(a.db)
    backend = modem.SimulatorBackend() if a.backend == "simulator" else modem.ModemManagerBackend()
    gw = core.Gateway(db, backend)
    gw.start()
    server.serve(gw, a.host, a.port)


if __name__ == "__main__":
    main()
