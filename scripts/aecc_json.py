#!/usr/bin/env python3
"""Minimale client voor de JSON-API van een AECC-batterij (Humsienk NOVA) op TCP 8080.

Bewust beperkt: alleen vijf acties, met vaste registers en een harde grens van 800 W.
  aecc_json.py <ip> get              lees de energiemanager-instellingen en alle 16 slots (verandert niets)
  aecc_json.py <ip> custom <watt>    custom-modus, slot 1 (3003) op <watt> (+ ontladen, - laden), cap 800 W
  aecc_json.py <ip> zelf             zelfverbruik ZONDER AI-planning (3021 = 0, 3022 = 1)
  aecc_json.py <ip> dal [HH:MM]      laden zoals het Troughs-plan van de app: zelfverbruik + slot 1 als
                                     dalslot 00:00-HH:MM (standaard 23:59; vermogen 0, netgrens huis
                                     NETGRENS_W, tot 100 %). Het laadvermogen bepaalt de batterij zelf met
                                     de laadstroom uit de app (bijv. 30 A ≈ 1,6 kW); HA kiest nooit
                                     een laadvermogen. De EMS verdeelt het laden over de rest van het slot
                                     (gezien 24-12): een vroege eindtijd laadt sneller, tot de laadstroom.
  aecc_json.py <ip> overschot        als dal, maar slot 00:00-23:59 met netgrens huis 0 W: laadt alleen
                                     van zon-overschot (wat anders het net op gaat) en ontlaadt niet
                                     (een Troughs-slot laadt alleen). Geen argumenten, geen vermogen.

Bij custom en zelf worden slots 2-16 (3004-3018) altijd leeggemaakt: een cloudplan dat daar
achterblijft kan anders met eigen vermogen (gezien: 2000 W) en eigen SOC-grenzen blijven lopen
en Min SOC (3023) negeren (StekkerDeal issue #36, gemeld op een Humsienk Nova 2500).

Er is bewust geen 'ai'-actie: 3021 = 1 zet de AI-modus van de app aan en laat de cloud
een dagplan in de slots schrijven, buiten de 800 W-grens om.

Waarden komen uit fonske/Voltdeer (rs485 stand alone) en StekkerDeal/aecc-battery-local.
De API bedient maar één client tegelijk: sluit de Humsienk-app tijdens gebruik.
"""
import json
import re
import socket
import sys

PORT = 8080
CAP_W = 800          # harde grens; ook naar 3039 geschreven
MIN_SOC = 12         # 3023: niet ontladen op of onder deze SOC
MAX_SOC = 100        # 3024: niet laden op of boven deze SOC
SLOT_REGS = [str(r) for r in range(3003, 3019)]   # 16 tijdslots
READ_REGS = [3000, *range(3003, 3019), 3020, 3021, 3022, 3023, 3024, 3026, 3029, 3030, 3039]
SLOT_OFF = f"0,00:00,00:00,0,0,0,0,0,0,{MAX_SOC},{MIN_SOC}"
# Dalslot, opgebouwd als het app-plan uit docs/ems-backup/2026-12-16.json ("1,01:00,07:00,0,2000,1,...").
# Veld 5 is de grens voor de netafname van het hele huis (geen batterijvermogen), veld 6 = 1 Troughs.
NETGRENS_W = 3500
# overschot: dalslot met netgrens 0 W, dus geen netafname om te laden. Vast; niet instelbaar.
OVERSCHOT_NETGRENS_W = 0
EINDTIJD = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def slot_dal(eind="23:59"):
    """Dalslot 00:00-eind zonder vermogen; eind moet HH:MM zijn en na 00:00 liggen."""
    if not EINDTIJD.match(eind) or eind == "00:00":
        sys.exit("dal neemt alleen een eindtijd HH:MM (00:01-23:59), geen vermogen")
    return f"1,00:00,{eind},0,{NETGRENS_W},1,0,0,0,{MAX_SOC},{MIN_SOC}"


def slot_overschot():
    """Troughs-slot de hele dag, zonder vermogen en zonder netafname: alleen zon-overschot laden."""
    return f"1,00:00,23:59,0,{OVERSCHOT_NETGRENS_W},1,0,0,0,{MAX_SOC},{MIN_SOC}"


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


def cleared_slots(first=SLOT_OFF):
    """Slot 1 krijgt `first`, slots 2-16 worden leeggemaakt."""
    return {reg: (first if reg == "3003" else SLOT_OFF) for reg in SLOT_REGS}


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ip, action = sys.argv[1], sys.argv[2]

    if action == "get":
        body = {"Get": "Energycontrolparameters", "RegControlAddr": READ_REGS}

    elif action == "custom":
        if len(sys.argv) != 4:
            sys.exit("custom vraagt een vermogen in W")
        w = max(-CAP_W, min(CAP_W, int(sys.argv[3])))
        slot = SLOT_OFF if w == 0 else f"1,00:00,23:59,{w},0,6,5,0,0,{MAX_SOC},{MIN_SOC}"
        body = {"Set": "Energycontrolparameters", "SetControlInfo": {
            "3000": "1", "3020": "6", "3021": "0", "3022": "0",
            "3026": "0", "3029": "0", "3030": "1",
            "3023": str(MIN_SOC), "3024": str(MAX_SOC), "3039": str(CAP_W),
            **cleared_slots(slot)}}

    elif action == "zelf":
        body = {"Set": "Energycontrolparameters", "SetControlInfo": {
            "3000": "1", "3020": "3", "3021": "0", "3022": "1", "3030": "0",
            "3023": str(MIN_SOC), "3024": str(MAX_SOC), "3039": str(CAP_W),
            **cleared_slots()}}

    elif action in ("dal", "overschot"):
        if action == "overschot":
            if len(sys.argv) != 3:
                sys.exit("overschot neemt geen argumenten: geen vermogen, geen tijd")
            slot = slot_overschot()
        else:
            if len(sys.argv) > 4:
                sys.exit("dal neemt alleen een eindtijd HH:MM, geen vermogen: dat staat in de app")
            slot = slot_dal(sys.argv[3]) if len(sys.argv) == 4 else slot_dal()
        body = {"Set": "Energycontrolparameters", "SetControlInfo": {
            "3000": "1", "3020": "3", "3021": "0", "3022": "1",
            "3026": "0", "3029": "1", "3030": "0",
            "3023": str(MIN_SOC), "3024": str(MAX_SOC), "3039": str(CAP_W),
            **cleared_slots(slot)}}

    else:
        sys.exit(f"onbekende actie '{action}' (toegestaan: get, custom, zelf, dal, overschot)")

    print(send(ip, body))


if __name__ == "__main__":
    main()
