# Humsienk NOVA in Home Assistant

Home Assistant-package om een **Humsienk NOVA 2500 W / 7,68 kWh** (AECC-platform) uit te lezen via
Modbus, zonder extra firmware of ESP32: Home Assistant praat zelf met de batterij via een
RS485-naar-ethernet-gateway.

> *English summary:* Home Assistant packages for the Humsienk NOVA (AECC platform) home battery.
> Reading: Modbus RTU via an RS485-to-Ethernet gateway (Waveshare RS485 TO POE ETH (B)), 9600 8N1,
> slave 1, holding registers, read-only. Optional control: price-based charge / hold / self-consumption
> through the battery's local JSON API (TCP 8080), discharge capped at 800 W, cloud AI planning always off,
> charge power left to the app. Register table: `docs/registers.md`.

**Status (v0.2, 28-12-2026):** het leespakket draait sinds december 2026 stabiel op één NOVA en **schrijft
niets** naar de batterij. De sturing (`packages/humsienk_sturing.yaml`) is optioneel, staat standaard uit en
draait sinds 22-12-2026 op dezelfde NOVA.

> **In ontwikkeling.** De sturing groeit mee met meer testen en meer meetdata: hoe de Humsienk reageert op
> dynamisch laden en ontladen (dalslot, laadsnelheid, balanceren tot 100 %), en hoe je de eigen opwek
> zoveel mogelijk zelf verbruikt in plaats van terug te leveren. Het doel is een batterij die klaar is
> voor het **einde van de salderingsregeling (1-1-2027)**: terugleveren levert dan weinig meer op, dus
> zonnestroom opslaan en goedkope uren benutten wordt belangrijker. Gedrag en instellingen kunnen per
> versie nog veranderen; lees bij elke update de [CHANGELOG](CHANGELOG.md).
> Elke nieuwe versie in de changelog wordt automatisch een [release](../../releases); volg de repo met
> *Watch → Custom → Releases* om een melding te krijgen.

## Zo ziet het eruit

![Dashboard: lading, vermogens, prijsoverzicht met advies, bewaking, energie per dag en 24 uur verloop met de verzonden stand](docs/img/dashboard.png)

*Het meegeleverde dashboard (`dashboards/humsienk.yaml`, alleen standaardkaarten). Onderaan 24 uur: 's avonds
zelfverbruik, vasthouden tot het dal, 's nachts laden tot ~100 % en daarna vasthouden voor de dure uren.*

## Wat je krijgt
- SOC, batterijvermogen, AC-laadvermogen uit het net, vermogen netpoort, noodstroom, PV, setpoint-terugmelding
- drie interne temperaturen (géén celtemperaturen, zie `docs/registers.md`)
- instellingen ter controle: uitgangsbegrenzing (800 W), energy save, netladestroom, netnorm, SOC-grenzen
- kWh-tellers voor het Energiedashboard (geladen, ontladen, uit het net geladen)
- prijsadvies op basis van EnergyZero: *laden / vasthouden / zelfverbruik* (alleen informatie)
- meldingen: storing, afwijkende begrenzing, temperatuur > 65 °C, SOC < 9 %, verbinding weg
- een dashboard met alleen standaardkaarten
- een script dat de energiemanager-instellingen van de wifimodule uitleest (JSON-API, `get`)
- gemiddelde inkoopprijs van de lading, en het rendement (RTE) per week van stopcontact tot stopcontact
- optioneel: **sturing** op prijs (zie hieronder)

## Hardware
- Humsienk NOVA, RJ45-poort voor RS485: **pin 7 = A, pin 8 = B**. Sluit de andere zes aders **niet** aan.
- Waveshare RS485 TO POE ETH (B) (of vergelijkbaar): TCP-server, poort 502, 9600 8N1,
  protocol *Modbus TCP to RTU*. Geen data? A en B omwisselen.
- Netwerkkabel (T568B) met één stekker eraf: wit-bruin (pin 7) naar A, bruin (pin 8) naar B.
  Nooit in de RJ45/PoE-poort van de Waveshare.

## Installatie
1. Zet `packages/humsienk.yaml` in `/config/packages/` (packages aanzetten in `configuration.yaml`:
   `homeassistant: packages: !include_dir_named packages`).
2. Zet `scripts/aecc_json.py` in `/config/scripts/` (nodig voor het EMS-uitleesscript en de sturing).
3. Neem de sleutels uit `secrets.yaml.example` over in je eigen `secrets.yaml`:
   IP van de gateway, IP van de wifimodule van de batterij, je notify-actie en de EnergyZero-entry.
4. Optioneel: `dashboards/humsienk.yaml` als dashboard in YAML-modus.
5. Configuratie controleren en Home Assistant herstarten.
6. Sturing: pas na een week alleen lezen, zie hieronder.

## Sturing (optioneel)
`packages/humsienk_sturing.yaml` volgt het prijsadvies uit het leespakket met drie vaste standen, via de
lokale JSON-API van de wifimodule (TCP 8080). Modbus blijft alleen-lezen.

| Stand | Commando | Wat de batterij doet |
|---|---|---|
| laden | `aecc_json.py <ip> dal HH:MM` | dalslot 00:00–HH:MM zoals een Troughs-plan uit de app, **zonder vermogen**: hij laadt met de laadstroom die je in de app hebt ingesteld |
| vasthouden | `aecc_json.py <ip> custom 0` | niets: lading bewaren voor de dure uren |
| zelfverbruik | `aecc_json.py <ip> zelf` | nul op de meter met de eigen P1-koppeling, max 800 W, AI-planning uit |

- Hoofdschakelaar `input_boolean.humsienk_sturing`, standaard uit. Uitzetten = terug naar zelfverbruik.
- HA stuurt bij een standwissel en elke 30 minuten opnieuw. Een waakhond stuurt opnieuw als de batterij
  niet doet wat gevraagd is.
- Elk commando zet de AI-planning uit (`3021 = 0`), houdt `3039` op 800 en **maakt slots 3004–3018 leeg**.
  Je app-plannen verdwijnen dus zodra de sturing aangaat: bewaar ze eerst met `script.humsienk_ems_uitlezen`.
- Ontladen alleen in de duurste kwartieren en alleen als het loont:
  `prijs >= inkoopprijs / 0,80 + € 0,03` (rondgangverlies en slijtage).
- De EMS verdeelt het laden over de rest van het dalslot: een ruim slot laadt traag (gezien ~0,47 kW bij
  een slot tot 23:59, ~1,15 kW bij een slot dat telkens opschoof). Daarom wordt het slot krap berekend
  (`slottempo` 2,5 kW) en elke 30 min verlengd zolang het advies laden blijft; laden gaat door tot 100 %.

Pas aan op je eigen situatie:
- `NETGRENS_W` in `scripts/aecc_json.py` (3500 W): grens voor de netafname van het **hele huis** tijdens laden.
- `MIN_SOC` (12 %) in het script en `min_soc` in het advies.
- `rendement`, `slijtage`, `laadtempo` en `verbruik` bovenaan de advies-template in `packages/humsienk.yaml`.

## Veiligheidsregels
Deze repo houdt zich aan de volgende regels; de tests in `tests/` bewaken ze.

1. **Geen beschrijfbare Modbus-entiteiten** (geen modbus `switch`, `number` of `select`).
2. **Geen Modbus-schrijfacties** (`modbus.write_register`/`write_coil`). Schrijven alleen via
   `scripts/aecc_json.py`: elk vermogen binnen −800..+800 W, ontladen max 800 W, laden alleen via het
   dalslot zonder vermogen, nooit AI-planning (`3021 = 1`), `3039` nooit boven 800.
3. Instellingen (begrenzing, energy save, laadstroom, plannen) wijzig je in de **Humsienk-app**, niet vanuit HA.
4. Nooit schrijven naar laadspanningen, ontlaadgrenzen, laadstromen, batterijtype, BMS-protocol,
   netnorm, eilandbedrijf of aan/uit (`0x9C40`). Er zijn meldingen van batterijen die na een
   gewijzigde instelling niet meer opstartten.
5. **Eerst een week alleen lezen**, en bewaar de EMS-configuratie (`script.humsienk_ems_uitlezen`) zodat
   je terug kunt. Pas daarna de sturing uitrollen.

## Bevindingen (één NOVA, firmware DSP V10.00, BMS V48.97)
- Tekens: 65031 negatief bij laden, 65032 positief, 65034 negatief bij afname.
- Rendement net → batterij ongeveer **94 %** (drie laadnachten).
- Het veld "Allowable temporary power draw" in een plan van de app is een grens voor de
  **netafname van het hele huis**, geen laadvermogen. Het laadvermogen stel je in met de
  netladestroom (30 A ≈ 1,6 kW).
- Temperaturen 30073–30075 liepen bij ~1,6 kW laden tot ~61 °C. Volgens Humsienk-support zijn het
  interne vermogensdelen, geen cellen; dat is normaal.
- Tijdens een laadslot in de app ontlaadt de batterij niet (support). Een laadslot na het nachtladen
  werkt daardoor als "vasthouden tot de avondpiek".
- De NOVA is **puur AC-gekoppeld**: de "solar"-aansluiting is een 230 V-stekker, geen DC-PV-ingang.
- De netnorm EN 50549-1/NL staat (nog) niet in de app-lijst.
- Modbus-uitlezing via een draadloze brug is betrouwbaar: één gemiste leesactie in een week.
- JSON-API: commando's komen binnen 2–3 s aan; de app moet dicht (één client tegelijk).
- Met een dalslot tot 23:59 laadde hij vlak met ~0,47 kW; met een slot tot 06:00 liep het op tot de
  laadstroomgrens (30 A ≈ 1,6 kW AC).

## Bronnen en dank
- [fonske/Voltdeer](https://github.com/fonske/Voltdeer) (ESPHome, "rs485 stand alone")
- [makstech/esphome-aecc](https://github.com/makstech/esphome-aecc) (registerkaart)
- [StekkerDeal/aecc-battery-local](https://github.com/StekkerDeal/aecc-battery-local) (JSON-API)
- Lunergy Modbus TCP-handleiding (zelfde AECC-platform)

## Disclaimer
Geen officiële Humsienk-software. Gebruik op eigen risico. Getest op één batterij; registers en
enum-waarden kunnen per firmware verschillen. Lees een waarde eerst na voordat je erop vertrouwt.

## Controles
```bash
yamllint packages/ dashboards/
ruff check scripts tests
pytest -q
```

### Zon-overschot bij vasthouden (optioneel, standaard uit)

Met `input_boolean.humsienk_overschot_laden` aan stuurt de sturing bij vasthouden `aecc_json.py overschot`
in plaats van `custom 0`: een Troughs-slot 00:00-23:59 zonder vermogen en met netgrens huis 0 W. Dat laadt
alleen wat anders teruggeleverd wordt en ontlaadt niet. **Onbevestigd** of 0 W op elke firmware "geen
netafname" betekent. Daarom bewaakt `automation.humsienk_bewaker_overschot` het: laadt de batterij 2 min
uit het net (laadvermogen > 100 W en P1 > 100 W) of ontlaadt hij (> 100 W), dan gaat de schakelaar uit
en stuurt de sturing `custom 0`, met een logboekregel en een melding. Vul daarvoor
`humsienk_p1_vermogen` in `secrets.yaml` in (zie `secrets.yaml.example`).
