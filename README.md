# Humsienk NOVA in Home Assistant (alleen lezen)

Home Assistant-package om een **Humsienk NOVA 2500 W / 7,68 kWh** (AECC-platform) uit te lezen via
Modbus, zonder extra firmware of ESP32: Home Assistant praat zelf met de batterij via een
RS485-naar-ethernet-gateway.

> *English summary:* Read-only Home Assistant package for the Humsienk NOVA (AECC platform) home battery.
> Modbus RTU via an RS485-to-Ethernet gateway (Waveshare RS485 TO POE ETH (B)), 9600 8N1, slave 1,
> holding registers. It writes nothing to the battery. Register table: `docs/registers.md`.

**Status:** draait sinds december 2026 stabiel op één NOVA. Het package **schrijft niets** naar de batterij.
Sturing (laden/ontladen op prijs) zit bewust niet in deze repo.

## Wat je krijgt
- SOC, batterijvermogen, AC-laadvermogen uit het net, vermogen netpoort, noodstroom, PV, setpoint-terugmelding
- drie interne temperaturen (géén celtemperaturen, zie `docs/registers.md`)
- instellingen ter controle: uitgangsbegrenzing (800 W), energy save, netladestroom, netnorm, SOC-grenzen
- kWh-tellers voor het Energiedashboard (geladen, ontladen, uit het net geladen)
- prijsadvies op basis van EnergyZero: *laden / vasthouden / zelfverbruik* (alleen informatie)
- meldingen: storing, afwijkende begrenzing, temperatuur > 65 °C, SOC < 9 %, verbinding weg
- een dashboard met alleen standaardkaarten
- een script dat de energiemanager-instellingen van de wifimodule uitleest (JSON-API, alleen `get`)

## Hardware
- Humsienk NOVA, RJ45-poort voor RS485: **pin 7 = A, pin 8 = B**. Sluit de andere zes aders **niet** aan.
- Waveshare RS485 TO POE ETH (B) (of vergelijkbaar): TCP-server, poort 502, 9600 8N1,
  protocol *Modbus TCP to RTU*. Geen data? A en B omwisselen.
- Netwerkkabel (T568B) met één stekker eraf: wit-bruin (pin 7) naar A, bruin (pin 8) naar B.
  Nooit in de RJ45/PoE-poort van de Waveshare.

## Installatie
1. Zet `packages/humsienk.yaml` in `/config/packages/` (packages aanzetten in `configuration.yaml`:
   `homeassistant: packages: !include_dir_named packages`).
2. Zet `scripts/aecc_json.py` in `/config/scripts/` (alleen nodig voor het EMS-uitleesscript).
3. Neem de sleutels uit `secrets.yaml.example` over in je eigen `secrets.yaml`:
   IP van de gateway, IP van de wifimodule van de batterij, je notify-actie en de EnergyZero-entry.
4. Optioneel: `dashboards/humsienk.yaml` als dashboard in YAML-modus.
5. Configuratie controleren en Home Assistant herstarten.

## Veiligheidsregels
Deze repo houdt zich aan de volgende regels; de tests in `tests/` bewaken ze.

1. **Geen beschrijfbare Modbus-entiteiten** (geen modbus `switch`, `number` of `select`).
2. **Geen Modbus-schrijfacties** (`modbus.write_register`/`write_coil`). Het JSON-script kan alleen `get`.
3. Instellingen (begrenzing, energy save, laadstroom, plannen) wijzig je in de **Humsienk-app**, niet vanuit HA.
4. Nooit schrijven naar laadspanningen, ontlaadgrenzen, laadstromen, batterijtype, BMS-protocol,
   netnorm, eilandbedrijf of aan/uit (`0x9C40`). Er zijn meldingen van batterijen die na een
   gewijzigde instelling niet meer opstartten.
5. Wil je zelf gaan sturen: lees eerst een week alleen, en bewaar de EMS-configuratie
   (`script.humsienk_ems_uitlezen`) zodat je terug kunt.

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
