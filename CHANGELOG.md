# Changelog

## v0.2.3 (28-12-2026)
- Advies rekent behoudend met een rendement van 0,80 (was 0,85): laden en leveren lonen pas als de dure
  prijs >= goedkope prijs / 0,80 + € 0,03 slijtage. Op vlakke dagen blijft de batterij vaker op vasthouden.

## v0.2.2 (28-12-2026)
- README: screenshot van het dashboard (`docs/img/dashboard.png`). Geen wijzigingen aan de packages.

## v0.2.1 (28-12-2026)
- Rustiger laden: `laadtempo` 1,2 en `slottempo` 1,6 (was 2,5), zodat de interne temperatuur (30075) ruim
  onder 65 °C blijft; temperatuurrem: bij 30075 >= 62 °C wordt het dalslot ruimer berekend.

## v0.2 (28-12-2026)
Eerste versie met sturing. In ontwikkeling: volgt uit meer testen en meetdata over dynamisch laden en
ontladen met de Humsienk, en het maximaal zelf verbruiken van de eigen opwek met het oog op het einde
van de salderingsregeling.

- Sturing (optioneel, standaard uit): `packages/humsienk_sturing.yaml` met de standen laden / vasthouden /
  zelfverbruik via de JSON-API.
- `scripts/aecc_json.py`: `custom <watt>` (±800 W), `zelf`, `dal [HH:MM]`; nooit AI-planning, altijd slots
  3004–3018 leeg.
- Advies: eindtijd voor het dalslot (`laad_eind`) en ontladen op de gemiddelde inkoopprijs van de lading.
- Leespakket: inkoopprijs, teller "geleverd aan huis" en RTE per week.
- Prijzen van morgen pas vanaf 14:00 (geen foutregels in de log), herkansing na middernacht.
- Stand volgen alleen op echte standwissels; geen dubbele commando's.
- Periodieke verzending op :07/:37; een mislukt commando wordt na 15 s één keer herhaald.
- Bewaker zon-overschot: schakelaar uit bij laden uit het net of ontladen (nieuw secret `humsienk_p1_vermogen`).
- Nieuw commando `overschot` (dalslot, netgrens 0 W): bij vasthouden zon-overschot laden zonder ontladen; schakelaar `input_boolean.humsienk_overschot_laden`, standaard uit.
- Ontladen tot het herlaadmoment: geen lading bewaren voor een piek na de volgende goedkope laadnacht (attribuut `herlaad_vanaf`).
- Inkoopprijs robuust bij herstart/reload: geen sprong door een tijdelijk unavailable teller.
- Krap dalslot (`slottempo`), zodat de EMS op de laadstroomgrens laadt; laden door tot 100 % (balanceren).

## v0.1 (22-12-2026)
- Leespakket (Modbus, alleen lezen), dashboard, EMS uitlezen, registertabel, tests en CI.
