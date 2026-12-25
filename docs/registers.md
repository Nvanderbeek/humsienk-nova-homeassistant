# Registers Humsienk NOVA (AECC)

Modbus RTU, 9600 8N1, slave 1, alle registers **holding** (functiecode 3).
Getest op één NOVA 2500 W / 7,68 kWh (DSP V10.00, BMS V48.97, collector 1.4.9.9.9.2.6), december 2026.

## In het package

| Register | Hex | Betekenis | Type | Opmerking |
|---|---|---|---|---|
| 65030 | 0xFE06 | SOC % | uint16 | |
| 65031 | 0xFE07 | batterijvermogen W | int16 | **+ = ontladen, − = laden** |
| 65032 | 0xFE08 | AC-laadvermogen uit het net W | int16 | positief tijdens laden; handig als "geladen uit het net" |
| 65034 | 0xFE0A | vermogen netpoort W | int16 | + = leveren, − = afname |
| 65039 | 0xFE0F | storing | uint16 | 0 = normaal |
| 65040 | 0xFE10 | noodstroomvermogen W | int16 | |
| 65046 | 0xFE16 | setpoint W (terugmelding) | int16 | + = ontladen; alleen gelezen |
| 65055 | 0xFE1F | PV-vermogen | int16 | ruw negatief bij opwek, scale −1 |
| 30073–30075 | 0x7579–0x757B | temperaturen, 0,1 °C | int16 | interne vermogensdelen, **geen cellen** (support); ~61 °C bij 1,6 kW laden is normaal |
| 41023 | 0xA03F | uitgangsbegrenzing W | uint16 | stekkerbatterij: 800 |
| 39630 | 0x9ACE | kopie uitgangsbegrenzing | uint16 | hoort gelijk te zijn aan 41023 |
| 41005 | 0xA02D | energy save | uint16 | 0 uit / 1 aan |
| 41009 | 0xA031 | netladestroom, 0,1 A | uint16 | 300 = 30 A, gelijk aan de app |
| 41027 | 0xA043 | netnorm | uint16 | 0 = GNL … 10 = EN50549-PL, in de volgorde van de app; 1 = VDE4105 bevestigd |
| 41115 | 0xA09B | SOC-alarm laag % | uint16 | gelezen: 15 |
| 41116 | 0xA09C | SOC uitschakelen % | uint16 | gelezen: 5 ("Low shutdown point" in de app) |
| 41117 | 0xA09D | SOC vol % | uint16 | gelezen: 100 |
| 41118 | 0xA09E | SOC omvormer → net % | uint16 | gelezen: 10 (de ontlaadgrens uit de app) |
| 41119 | 0xA09F | SOC net → omvormer % | uint16 | gelezen: 100 |

Instellingen scant het package eens per 10 minuten; metingen elke 10–60 s.

## Bekend, nog niet in het package (niet bevestigd op de NOVA)
Uit de Lunergy-handleiding, makstech en fonske. Lees eerst één keer met de hand: herhaald lezen van
een ongeldig adres kan Modbus laten hangen.

| Register | Hex | Betekenis | Type |
|---|---|---|---|
| 65033 | 0xFE09 | beschikbaar laadvermogen W | int16 |
| 65035 | 0xFE0B | nominaal vermogen W | int16 |
| 65037 | 0xFE0D | nominaal batterijvermogen W | int16 |
| 65038 | 0xFE0E | 0 = ontladen, 1 = laden | uint16 |
| 65051–65052 | 0xFE1B | alarmvlaggen (betekenis onbekend) | uint32 |
| 52050–52051 | 0xCB52 | totaal geladen, 0,1 kWh, laag woord eerst (`swap: word`) | uint32 |
| 52052–52053 | 0xCB54 | totaal ontladen, 0,1 kWh, laag woord eerst | uint32 |

## Nooit schrijven
`0x9C40`/40000 (aan/uit), 40001 (herstart), 65044 (update-enable), 65047/65048 (fase B/C),
laadspanningen (0xA08D–0xA098), laadstromen (0xA02F–0xA031), batterijtype (0xA08C),
BMS-protocol (0xA09A), netnorm (0xA043), eilandbedrijf (0xA069).

## JSON-API van de wifimodule (TCP 8080)
Eén client tegelijk: sluit de Humsienk-app. Alleen 2,4 GHz-wifi.
`scripts/aecc_json.py <ip> get` leest deze energiemanager-registers (de sturing schrijft alleen deze):

| Register | Betekenis |
|---|---|
| 3000 | EMS aan (1) |
| 3003–3018 | 16 tijdslots (plannen uit de app) |
| 3020 | werkmodus: 3 = Auto, 6 = Custom |
| 3021 | AI-planning van de cloud (0 = uit) |
| 3022 | Zero Feeder-in (1 = aan) |
| 3023 / 3024 | min / max SOC % |
| 3039 | grens lokale sturing W |

Slotformaat, zoals de app een Troughs-plan schrijft:
`1,00:00,06:00,0,3500,1,0,0,0,100,3`

| Veld | Voorbeeld | Betekenis (afgeleid, niet officieel) |
|---|---|---|
| 1 | 1 | slot aan |
| 2–3 | 00:00–06:00 | tijdvak |
| 4 | 0 | vermogen (+ ontladen, − laden); 0 bij een app-plan |
| 5 | 3500 | "Allowable temporary power draw": grens netafname van het **hele huis** |
| 6 | 1 | soort slot (1 = Troughs, vermoedelijk) |
| 10 | 100 | laden tot SOC |
| 11 | 3 | ondergrens van het slot; volgens support gaat Min SOC (3023) vóór |

Let op als je zelf gaat sturen: met `3021 = 1` (AI) schrijft de cloud eigen plannen in de slots,
ook met meer vermogen dan je lokale grens (StekkerDeal issue #36). Een modus wisselen wist alleen
slot 3003; de rest blijft staan.

## Wat de sturing schrijft

| Register | `zelf` | `custom 0` | `dal HH:MM` |
|---|---|---|---|
| 3000 | 1 | 1 | 1 |
| 3003 | leeg | leeg | `1,00:00,HH:MM,0,3500,1,0,0,0,100,12` |
| 3004–3018 | leeg | leeg | leeg |
| 3020 | 3 | 6 | 3 |
| 3021 | 0 | 0 | 0 |
| 3022 | 1 | 0 | 1 |
| 3023 / 3024 | 12 / 100 | 12 / 100 | 12 / 100 |
| 3039 | 800 | 800 | 800 |

Leeg = `0,00:00,00:00,0,0,0,0,0,0,100,12`.
