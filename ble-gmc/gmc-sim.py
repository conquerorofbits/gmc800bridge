#!/usr/bin/env python3
"""Attrappe eines GMC-800 an einem Pseudo-Terminal, zum Testen der BLE-Brücke ohne Gerät.

Legt ein Pseudo-Terminal an, verlinkt es nach --link (Standard ~/gmc-sim) und beantwortet
die Befehle, die übliche Apps zum Auslesen benutzen:
  <HEARTBEAT0>>, <GETVER>>, <GETSERIAL>>, <GETCPS>>, <GetSPISA>>, <SPIR aaa ss>>,
  <SETDATETIME YMDhms>>
Der Flash-Inhalt kommt aus --flash (Rohdaten des Verlaufsspeichers, z. B. von einem echten Gerät); der Rest
des Speichers ist 0xFF. Antworten werden im Tempo einer 115200-Baud-Leitung gesendet.

Der Dienst ble-gmc nimmt die Attrappe nur, wenn ein Drop-in ihren Pfad als zweites --device nennt
(nur auf einem Test-Pi, siehe ble-gmc/README.md, „Probelauf ohne Gerät“).

Aufruf: python3 gmc-sim.py --flash speicher.bin [--link ~/gmc-sim] [--extra-byte]
"""
import argparse
import os
import random
import signal
import time
import tty

MEMORY = 1 << 21


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--flash", required=True)
    p.add_argument("--link", default=os.path.expanduser("~/gmc-sim"))
    p.add_argument("--extra-byte", action="store_true",
                   help="wie das echte Gerät gelegentlich ein Byte mehr nach SPIR senden")
    p.add_argument("--no-pacing", action="store_true", help="ohne 115200-Baud-Tempo antworten")
    args = p.parse_args()

    flash = open(args.flash, "rb").read()
    used = len(flash)
    image = flash + b"\xff" * (MEMORY - used)

    master, slave = os.openpty()
    tty.setraw(master)
    tty.setraw(slave)
    name = os.ttyname(slave)
    if os.path.lexists(args.link):
        os.remove(args.link)
    os.symlink(name, args.link)
    os.chmod(name, 0o666)

    def remove_link(*_):
        # Ein verwaister Link könnte später auf ein fremdes Terminal zeigen.
        if os.path.islink(args.link) and os.readlink(args.link) == name:
            os.remove(args.link)
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, remove_link)
    signal.signal(signal.SIGINT, remove_link)
    signal.signal(signal.SIGHUP, remove_link)
    print(f"GMC-800-Attrappe an {name} (Link {args.link}), Flash belegt {used} Bytes", flush=True)

    def send(data):
        if args.no_pacing:
            os.write(master, data)
            return
        for i in range(0, len(data), 64):        # ~11,5 kB/s wie 115200 Baud
            os.write(master, data[i:i + 64])
            time.sleep(64 / 11520)

    buf = b""
    pages = 0
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            time.sleep(0.2)                      # kein Gegenüber geöffnet
            continue
        buf += chunk
        while True:
            start = buf.find(b"<")
            if start < 0:
                buf = b""
                break
            buf = buf[start:]
            if buf.startswith(b"<SPIR"):
                if len(buf) < 12:
                    break
                cmd, buf = buf[:12], buf[12:]
                addr = int.from_bytes(cmd[5:8], "big")
                size = int.from_bytes(cmd[8:10], "big")
                pages += 1
                if pages <= 3 or pages % 100 == 0:
                    print(f"SPIR Adresse {addr} Länge {size} (Nr. {pages})", flush=True)
                reply = image[addr:addr + size]
                if args.extra_byte and random.random() < 0.1:
                    reply += b"\x00"
                send(reply)
                continue
            if buf.startswith(b"<SETDATETIME"):
                if len(buf) < 20:
                    break
                cmd, buf = buf[:20], buf[20:]
                print(f"SETDATETIME {list(cmd[12:18])}", flush=True)
                send(b"\xaa")
                continue
            end = buf.find(b">>")
            if end < 0:
                break
            cmd, buf = buf[:end + 2], buf[end + 2:]
            print(f"Befehl {cmd.decode(errors='replace')}", flush=True)
            if cmd == b"<GETVER>>":
                send(b"GMC-800Re 1.10-SIM")
            elif cmd == b"<GETSERIAL>>":
                send(bytes.fromhex("f488a2b1c2d3e4"))
            elif cmd == b"<GETCPS>>":
                send(random.randint(0, 3).to_bytes(4, "big"))
            elif cmd == b"<GetSPISA>>":
                send(used.to_bytes(3, "big"))
            elif cmd == b"<HEARTBEAT0>>":
                pass
            else:
                print(f"unbekannter Befehl {cmd!r}", flush=True)


if __name__ == "__main__":
    main()
