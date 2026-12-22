#!/usr/bin/env python3
"""Alleen-lezen client voor de JSON-API van een AECC-batterij (Humsienk NOVA) op TCP 8080.

  aecc_json.py <ip> get    lees de energiemanager-instellingen en alle 16 tijdslots

Deze versie kan niets schrijven: er bestaat alleen de actie `get`.
De API bedient maar één client tegelijk: sluit de Humsienk-app tijdens gebruik.
Register- en slotbetekenissen: docs/registers.md.
"""
import json
import socket
import sys

PORT = 8080
READ_REGS = [3000, *range(3003, 3019), 3020, 3021, 3022, 3023, 3024, 3026, 3029, 3030, 3039]


def send(ip, body):
    msg = dict(body, SerialNumber=1, CommandSource="HA")
    data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
    with socket.create_connection((ip, PORT), timeout=5) as s:
        s.settimeout(10)
        s.sendall(data)
        reply = b""
        depth = 0
        started = False
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            reply += chunk
            for c in chunk.decode(errors="ignore"):
                if c == "{":
                    depth += 1
                    started = True
                elif c == "}":
                    depth -= 1
            if started and depth <= 0:
                break
            if len(reply) > 16384:
                break
    return reply.decode(errors="replace").strip()


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    ip, action = sys.argv[1], sys.argv[2]
    if action != "get":
        sys.exit(f"onbekende actie '{action}': deze versie kan alleen lezen (get)")
    print(send(ip, {"Get": "Energycontrolparameters", "RegControlAddr": READ_REGS}))


if __name__ == "__main__":
    main()
