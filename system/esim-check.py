#!/usr/bin/env python3
"""Controleert of de actieve SIM een eSIM-chip (eUICC) is, via AT-commando's.

Gebruik (ModemManager eerst stoppen, anders is de poort bezet):
    sudo systemctl stop sms-gateway ModemManager
    sudo python3 esim-check.py /dev/ttyUSB2
    sudo systemctl start ModemManager sms-gateway
"""
import os
import re
import select
import sys
import termios
import time

ISD_R = "A0000005591010FFFFFFFF8900000100"  # vaste naam van het eSIM-beheerdeel (GSMA SGP.22)
GET_EID = "81E2910006BF3E035C015A"


def open_port(port):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    a = termios.tcgetattr(fd)
    a[0] = 0                                                  # iflag
    a[1] = 0                                                  # oflag
    a[2] = termios.CS8 | termios.CLOCAL | termios.CREAD       # cflag
    a[3] = 0                                                  # lflag
    a[4] = a[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


def at(fd, cmd, wait=4.0, show=True):
    os.write(fd, (cmd + "\r").encode())
    out, end = b"", time.time() + wait
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try:
                out += os.read(fd, 4096)
            except BlockingIOError:
                pass
        if re.search(rb"\r\n(OK|ERROR|\+CME ERROR[^\r]*)\r\n", out):
            break
    txt = out.decode(errors="replace").replace("\r", "").strip()
    if show:
        print(f"> {cmd}\n{txt or '(geen antwoord)'}\n")
    return txt


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB2"
    try:
        fd = open_port(port)
    except OSError as e:
        sys.exit(f"Kan {port} niet openen: {e}\nDraait ModemManager nog? Stop die eerst (zie bovenaan dit script).")

    print(f"== Poort {port}\n")
    if "OK" not in at(fd, "AT", show=False):
        sys.exit("Geen antwoord op AT. Probeer een andere poort (zie 'mmcli -m 0', regel 'ports', poort met '(at)').")
    at(fd, "ATE0", show=False)
    at(fd, "ATI")
    at(fd, "AT+CPIN?")
    ccid = at(fd, "AT+CCID")
    if "ERROR" in ccid:
        at(fd, "AT+ICCID")

    print("== Test: is de actieve SIM een eSIM-chip?\n")
    if "ERROR" in at(fd, "AT+CCHO=?", show=False):
        print("UITSLAG: de module ondersteunt geen logische kanalen (AT+CCHO).")
        print("Een eSIM beheren met lpac via AT-commando's werkt dan niet met deze module.")
        return
    res = at(fd, f'AT+CCHO="{ISD_R}"')
    m = re.search(r"(?:\+CCHO:\s*)?(\d+)\s*\nOK", res + "\n") or re.search(r"\+CCHO:\s*(\d+)", res)
    if not m or "ERROR" in res:
        print("UITSLAG: geen eSIM-chip gevonden. De actieve SIM is een gewone SIM-kaart")
        print("(of er zit geen SIM in). De module zelf ondersteunt wel logische kanalen, dus een")
        print("eSIM-kaart in het SIM-slot zou met lpac te beheren moeten zijn.")
        return
    ch = m.group(1)
    eid = at(fd, f'AT+CGLA={ch},22,"{GET_EID}"')
    at(fd, f"AT+CCHC={ch}", show=False)
    found = re.search(r"5A10([0-9A-F]{32})", eid.upper())
    print("UITSLAG: de actieve SIM is een eSIM-chip (eUICC).")
    if found:
        print(f"EID: {found.group(1)}")
    print("Een eSIM-profiel installeren met lpac via deze poort zou moeten werken.")


if __name__ == "__main__":
    main()
