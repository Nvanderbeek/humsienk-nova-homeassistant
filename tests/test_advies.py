"""Renders the 'Humsienk stand advies' template with jinja2 and HA-like helpers."""
import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jinja2
import pytest
import yaml

PACKAGE = Path(__file__).resolve().parent.parent / "packages" / "humsienk.yaml"


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda loader, node: "secret")


def advies_entry():
    for entry in yaml.load(PACKAGE.read_text(encoding="utf-8"), Loader=Loader)["template"]:
        for s in entry.get("sensor", []):
            if s["unique_id"] == "humsienk_stand_advies":
                return entry, s
    raise AssertionError("advies-sensor niet gevonden")


def native(text):
    text = text.strip()
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text


START = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)


def winterdag():
    """96 kwartieren all-in: nacht 0,26, dag 0,29, avondpiek 17-20 u 0,39, laat 0,29."""
    p = []
    for q in range(96):
        h = q // 4
        p.append(0.26 if h < 6 else 0.39 if 17 <= h < 20 else 0.29)
    return p


# All-in uurprijzen incl. btw van 6-12-2026 (jeroen.nl, indicatief; start 5-12 23:00 UTC).
# De EnergyZero-reeks bleek marktprijs incl. btw (0,23523 x 1,21 = 0,28463).
ECHT_6_DEC = [0.41809, 0.4137, 0.40547, 0.39467, 0.39382, 0.39413, 0.39373, 0.40096, 0.41161,
              0.41267, 0.41618, 0.42196, 0.42538, 0.42544, 0.43227, 0.47139, 0.49819, 0.52735,
              0.52823, 0.51476, 0.51032, 0.47865, 0.46355, 0.44117]
ECHT_START = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)


def run(prijzen, soc, uur, zon=False, interval=15, start=None, inkoop=None, temp=None):
    entry, sensor = advies_entry()
    start = start or START
    now = start + timedelta(hours=uur, minutes=1)
    states = {
        "sensor.humsienk_soc": str(soc),
        "input_boolean.humsienk_zonmodus": "on" if zon else "off",
        "sensor.humsienk_inkoopprijs": "unknown" if inkoop is None else str(inkoop),
        "sensor.humsienk_temperatuur_3": "unknown" if temp is None else str(temp),
    }
    attrs = {"prijzen": prijzen, "start": start.isoformat(sep=" ") if prijzen else None, "interval": interval}

    def as_timestamp(v, default=None):
        if isinstance(v, datetime):
            return v.timestamp()
        try:
            return datetime.fromisoformat(v).timestamp()
        except (TypeError, ValueError):
            return default

    env = jinja2.Environment()
    env.globals.update(
        states=lambda e: states.get(e, "unknown"),
        is_state=lambda e, v: states.get(e) == v,
        state_attr=lambda e, a: attrs.get(a) if e == "sensor.humsienk_marktprijzen" else None,
        now=lambda: now,
        as_timestamp=as_timestamp,
        today_at=lambda t: now.replace(hour=int(t[:2]), minute=int(t[3:]), second=0, microsecond=0),
    )
    env.filters["timestamp_custom"] = lambda ts, fmt: datetime.fromtimestamp(ts, UTC).strftime(fmt)
    ctx = {}
    for name, tpl in entry["actions"][0]["variables"].items():
        ctx[name] = native(env.from_string(tpl).render(**ctx)) if isinstance(tpl, str) else tpl
    return env.from_string(sensor["state"]).render(**ctx).strip(), ctx


def test_laden_in_goedkope_nacht():
    assert run(winterdag(), soc=20, uur=2)[0] == "laden"


def test_zelfverbruik_in_avondpiek():
    assert run(winterdag(), soc=90, uur=18)[0] == "zelfverbruik"


def test_vasthouden_overdag_als_vol():
    assert run(winterdag(), soc=100, uur=11)[0] == "vasthouden"


def test_overdag_bijladen_voor_piek_als_het_loont():
    # 90 %: 0,29 laden om op 0,42 te ontladen loont (0,29 / 0,80 + 0,03 = 0,3925)
    p = [0.42 if 17 <= q // 4 < 20 else x for q, x in enumerate(winterdag())]
    assert run(p, soc=90, uur=11)[0] == "laden"


def test_overdag_niet_bijladen_bij_te_kleine_spreiding():
    # winterdag: 0,29 laden voor een piek van 0,39 loont bij rendement 0,80 net niet (0,3925 > 0,39)
    assert run(winterdag(), soc=90, uur=11)[0] == "vasthouden"


def test_overdag_vasthouden_als_bijladen_niet_loont():
    p = [0.26 if q < 24 else 0.33 if q < 68 or q >= 80 else 0.39 for q in range(96)]
    # dag 0,33; 0,33 / 0,80 + 0,03 = 0,4425 > piek 0,39
    assert run(p, soc=90, uur=11)[0] == "vasthouden"


def test_vol_dan_niet_laden():
    assert run(winterdag(), soc=100, uur=2)[0] == "vasthouden"


def test_vlakke_prijzen_niet_laden():
    assert run([0.20] * 96, soc=20, uur=2)[0] != "laden"


def test_kleine_spreiding_niet_laden():
    # 0,26 vs 0,30: 0,26 / 0,80 + 0,03 = 0,355 > 0,30
    p = [0.26 if q < 24 else 0.30 for q in range(96)]
    assert run(p, soc=20, uur=2)[0] != "laden"


def test_geen_prijzen_zelfverbruik():
    assert run([], soc=50, uur=2)[0] == "zelfverbruik"


def test_zonmodus_laadt_niet_uit_net():
    stand, _ = run(winterdag(), soc=20, uur=2, zon=True)
    assert stand == "zelfverbruik"


def test_zonmodus_laadt_bij_negatieve_prijs():
    p = winterdag()
    p[8] = -0.05
    assert run(p, soc=20, uur=2, zon=True)[0] == "laden"


@pytest.mark.parametrize("uur", range(24))
def test_altijd_geldige_stand(uur):
    assert run(winterdag(), soc=50, uur=uur)[0] in {"laden", "vasthouden", "zelfverbruik"}


@pytest.mark.parametrize(("lokaal_uur", "soc", "verwacht"), [
    (4, 20, "laden"),           # 04:00, 0,394: goedkoopste uren; piek 0,528 >= 0,394 / 0,80 + 0,03 = 0,5225
    (17, 90, "zelfverbruik"),   # 17:00, 0,527 >= 0,5225: piek
    (10, 100, "vasthouden"),    # 10:00, vol
    (20, 80, "vasthouden"),     # 20:00, 0,510 < 0,5225 (bij 0,85 nog zelfverbruik: >= 0,494)
    (21, 80, "vasthouden"),     # 21:00, 0,479 < 0,394 / 0,80 + 0,03 = 0,5225
])
def test_echte_uurprijzen_6_december(lokaal_uur, soc, verwacht):
    # index 0 = 00:00 lokaal (5-12 23:00 UTC)
    stand, ctx = run(ECHT_6_DEC, soc=soc, uur=lokaal_uur, interval=60, start=ECHT_START)
    assert ctx["iv"] == 60
    assert stand == verwacht


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "energyzero_2026-12-06_all_in_quarter.json"


def echte_kwartieren():
    import json
    d = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return d["prijzen"], datetime.fromisoformat(d["start"]), d["interval"]


def simuleer_dag(soc=20.0, verbruik_kw=0.5):
    """Loopt de echte EnergyZero-kwartieren van 6-12-2026 door; geeft (stand per kwartier, eind-SOC)."""
    p, start, iv = echte_kwartieren()
    standen = []
    for q in range(len(p)):
        stand, _ = run(p, soc=round(soc), uur=q * iv / 60, interval=iv, start=start)
        if stand == "laden":
            soc = min(100.0, soc + 1.4 * 0.25 / 7.68 * 100)
        elif stand == "zelfverbruik":
            soc = max(12.0, soc - verbruik_kw / 0.94 * 0.25 / 7.68 * 100)
        standen.append(stand)
    return standen, soc


def test_echte_kwartieren_laden_in_nacht_ontladen_in_piek():
    standen, _ = simuleer_dag()
    p, _, _ = echte_kwartieren()
    geladen = [p[q] for q, s in enumerate(standen) if s == "laden"]
    ontladen = [p[q] for q, s in enumerate(standen) if s == "zelfverbruik"]
    assert geladen and ontladen
    # gemiddeld loont het: laadprijs / rendement + slijtage onder de gemiddelde ontlaadprijs
    gem = sum(geladen) / len(geladen)
    assert gem / 0.80 + 0.03 <= sum(ontladen) / len(ontladen)
    # laden alleen onder het daggemiddelde
    assert max(geladen) < sum(p) / len(p)
    # piek 17:00-18:00 lokaal (kwartier 68-71) wordt gedekt
    assert all(standen[q] == "zelfverbruik" for q in range(68, 72))
    # geen laden tijdens de middagpiek
    assert all(s != "laden" for s in standen[60:84])


def test_laad_eind_volgt_krappe_laadduur():
    """Dalslot eindigt na de slotduur (6,1 kWh / 1,6 kW = 16 kwartieren vanaf 02:00), niet om 23:59 en niet
    na de geplande laadduur (6,1 kWh / 1,2 kW = 21 kwartieren). De EMS haalt ~80 % van het slottempo:
    ~1,3 kW, rustiger dan de volle laadstroom (28-12: 30075 64,6 °C bij ~1,65 kW)."""
    stand, ctx = run(winterdag(), soc=20, uur=2)
    assert stand == "laden"
    assert ctx["n_laden"] == 21
    assert ctx["n_slot"] == 16
    assert ctx["laad_eind"].strip() == "06:00"


def test_temperatuurrem_maakt_slot_ruimer():
    """30075 >= 62 °C: slot berekend met slottempo_warm (1,2 kW), dus later einde en rustiger laden;
    niet voorbij het blok kwartieren <= drempel_laden."""
    p = [0.10 if 4 <= q < 16 else 0.39 for q in range(96)]      # goedkoop 01:00-04:00
    koel = run(p, soc=70, uur=1)[1]
    warm = run(p, soc=70, uur=1, temp=62)[1]
    assert koel["warm"] is False and warm["warm"] is True
    assert warm["n_slot"] > koel["n_slot"]
    assert warm["laad_eind"].strip() > koel["laad_eind"].strip()
    assert warm["laad_eind"].strip() <= "04:00"


def test_laad_eind_einde_goedkoop_blok():
    """Goedkoop 02:00-04:00 en 06:00-08:00, ertussen duurder: het eerste slot eindigt om 04:00, ook al
    is de laadduur langer (14 kwartieren). Om 06:00 stuurt de sturing opnieuw laden met een nieuwe eindtijd."""
    p = [0.30] * 96
    p[8:16] = [0.10] * 8
    p[24:32] = [0.10] * 8
    p[72] = 0.45
    stand, ctx = run(p, soc=40, uur=2)
    assert stand == "laden"
    assert ctx["laad_eind"].strip() == "04:00"


def test_laad_eind_minstens_een_uur():
    """Eén goedkoop kwartier: het slot loopt toch minstens een uur vanaf het begin van het kwartier."""
    p = [0.30] * 96
    p[8] = 0.10                      # 02:00-02:15
    p[72] = 0.45                     # piek, zodat laden loont
    stand, ctx = run(p, soc=95, uur=2)
    assert stand == "laden"
    assert ctx["laad_eind"].strip() == "03:00"


def test_laad_eind_nooit_na_middernacht():
    p = [0.30] * 92 + [0.10] * 4 + [0.30] * 96   # goedkoop 23:00-24:00, morgen duurder
    p[96 + 72] = 0.45
    stand, ctx = run(p, soc=90, uur=23)
    assert stand == "laden"
    assert ctx["laad_eind"].strip() == "23:59"


def test_inkoopprijs_maakt_ontladen_mogelijk():
    """25-12: goedkoop geladen (0,16), vandaag minimaal 0,233 en piek 0,304. Met de laagste prijs van
    vandaag als basis blijft hij vasthouden; met de echte inkoopprijs levert hij in de piek."""
    p = [0.233] * 68 + [0.304] * 12 + [0.26] * 16
    assert run(p, soc=50, uur=17.5)[0] == "vasthouden"
    assert run(p, soc=50, uur=17.5, inkoop=0.16)[0] == "zelfverbruik"


def test_dure_inkoop_houdt_vast():
    p = [0.233] * 68 + [0.304] * 12 + [0.26] * 16
    assert run(p, soc=50, uur=17.5, inkoop=0.30)[0] == "vasthouden"


def inkoop_entry():
    for entry in yaml.load(PACKAGE.read_text(encoding="utf-8"), Loader=Loader)["template"]:
        for s in entry.get("sensor", []):
            if s["unique_id"] == "humsienk_inkoopprijs":
                return s
    raise AssertionError("inkoopprijs-sensor niet gevonden")


class Staat:
    def __init__(self, state, attributes=None):
        self.state = state
        self.attributes = attributes or {}


def inkoop(oud, vorige, teller, soc, prijs, bekend=True, attribuut=False):
    advies = {"prijs_nu": prijs, "prijzen_bekend": bekend}
    env = jinja2.Environment()
    env.globals.update(
        states=lambda e: str(soc) if e == "sensor.humsienk_soc" else "unknown",
        state_attr=lambda e, a: advies.get(a) if e == "sensor.humsienk_stand_advies" else None,
    )
    s = inkoop_entry()
    this = Staat(str(oud), {} if vorige is None else {"teller": vorige})
    tpl = s["attributes"]["teller"] if attribuut else s["state"]
    out = env.from_string(tpl).render(this=this, trigger={"to_state": Staat(str(teller))}).strip()
    return None if out == "None" else float(out)


def test_inkoopprijs_gewogen_gemiddelde():
    # 18 % boven min-SOC = 1,47 kWh (AC), waarvan 1 kWh net geladen voor 0,30; rest stond op 0,16
    assert inkoop(0.16, 10.0, 11.0, soc=30, prijs=0.30) == pytest.approx(0.255, abs=0.001)


def test_inkoopprijs_ontladen_verandert_niets():
    assert inkoop(0.16, 11.0, 11.0, soc=20, prijs=0.40) == 0.16


def test_inkoopprijs_eerste_laadstap_neemt_prijs():
    assert inkoop("unknown", 10.0, 10.5, soc=40, prijs=0.17) == 0.17


def test_inkoopprijs_lege_batterij_vergeet_oude_prijs():
    assert inkoop(0.30, 10.0, 10.1, soc=12, prijs=0.15) == pytest.approx(0.15)


def test_start_gisteren_na_timeout_om_middernacht():
    """API-time-out om 00:01: de sensor houdt gisteren + vandaag vast (start = gisteren). Het advies moet
    dan de kwartieren van vandaag gebruiken, niet die van gisteren."""
    gisteren = [0.50] * 96                     # duur: zou nooit laden geven
    vandaag = winterdag()
    stand, ctx = run(gisteren + vandaag, soc=20, uur=24 + 2, start=START)
    assert ctx["i"] == 96 + 8                  # 02:00 vandaag
    assert ctx["toekomst"][0] == vandaag[8]
    assert stand == "laden"
    assert ctx["laad_eind"].strip() == "06:00"


def test_laden_tot_100_procent():
    """Balanceren: in een goedkoop blok doorladen tot 100 %, niet stoppen bij 98 %."""
    assert run(winterdag(), soc=98, uur=3)[0] == "laden"
    assert run(winterdag(), soc=99, uur=3)[0] == "laden"
    assert run(winterdag(), soc=100, uur=3)[0] != "laden"


def test_slot_verlengt_bij_trage_lading():
    """Laadt hij trager dan gepland, dan geeft het volgende commando (30 min later) een nieuw, later einde
    zolang het goedkope blok loopt."""
    eerst = run(winterdag(), soc=20, uur=2)[1]["laad_eind"].strip()
    later = run(winterdag(), soc=26, uur=2.5)[1]["laad_eind"].strip()
    assert later > eerst


def test_inkoopprijs_negeert_sprong_na_reload():
    """27-12: na een reload stond de teller op 0 en kwam er ~54 kWh 'nieuwe lading' bij; zo'n stap telt niet."""
    assert inkoop(0.122, 0.0, 54.3, soc=60, prijs=0.25) == 0.122
    assert inkoop(0.122, 10.0, 11.2, soc=60, prijs=0.25) == 0.122       # > 1 kWh in één stap


def test_inkoopprijs_zonder_prijzen_telt_niet():
    """27-12 13:14: prijzen nog niet geladen (prijs_nu 0,000): de stap telt niet mee."""
    assert inkoop(0.122, 10.0, 10.2, soc=60, prijs=0.0, bekend=False) == 0.122


def test_teller_alleen_geldige_waarde():
    assert inkoop(0.122, 10.0, 10.2, soc=60, prijs=0.2, attribuut=True) == 10.2
    assert inkoop(0.122, 10.0, "unavailable", soc=60, prijs=0.2, attribuut=True) == 10.0


def test_inkoopprijs_trigger_negeert_unavailable():
    pkg = yaml.load(PACKAGE.read_text(encoding="utf-8"), Loader=Loader)
    entry = next(e for e in pkg["template"]
                 if any(s.get("unique_id") == "humsienk_inkoopprijs" for s in e.get("sensor", [])))
    trig = entry["triggers"][0]
    for veld in ("not_from", "not_to"):
        assert set(trig[veld]) == {"unknown", "unavailable"}


def twee_dagen():
    """27/28-12 vereenvoudigd: avond 1 € 0,27, nacht € 0,14, dag € 0,22, avond 2 € 0,32."""
    p = []
    for q in range(192):
        h = q // 4
        if h < 7 or 24 <= h < 31:
            p.append(0.14)
        elif 15 <= h < 20:
            p.append(0.27)
        elif 39 <= h < 44:
            p.append(0.32)
        else:
            p.append(0.22)
    return p


def test_ontladen_als_de_nacht_erna_weer_vol_kan():
    """Avond 1 leveren: de batterij kan in de nacht weer helemaal vol vóór de duurdere avond 2."""
    stand, ctx = run(twee_dagen(), soc=55, uur=17, inkoop=0.14)
    assert stand == "zelfverbruik"
    assert ctx["herlaad"] == (24 - 17) * 4               # begin van de nacht, gezien vanaf nu
    assert ctx["drempel_ontladen"] <= 0.27


def test_vasthouden_zonder_herlaadblok():
    """Alleen de prijzen van vandaag (morgen nog onbekend): geen herlaadblok, gedrag als voorheen."""
    p = [0.14 if q < 28 else 0.27 if 60 <= q < 80 else 0.32 if q >= 80 else 0.22 for q in range(96)]
    stand, ctx = run(p, soc=30, uur=17, inkoop=0.14)
    assert ctx["herlaad"] == 0
    assert stand == "vasthouden"                          # bewaart de lading voor 20-24 u (€ 0,32)


def test_herlaadblok_niet_bij_verspreide_goedkope_kwartieren():
    """Goedkope kwartieren verspreid over de dag zijn geen herlaadblok: daarin kan hij niet vol."""
    p = [0.27 if 15 <= q // 4 < 20 else 0.14 if q >= 96 and q % 4 == 0 else 0.30 for q in range(192)]
    assert run(p, soc=55, uur=17, inkoop=0.14)[1]["herlaad"] == 0
