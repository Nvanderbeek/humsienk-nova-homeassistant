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


def run(prijzen, soc, uur, zon=False, interval=15, start=None):
    entry, sensor = advies_entry()
    start = start or START
    now = start + timedelta(hours=uur, minutes=1)
    states = {
        "sensor.humsienk_soc": str(soc),
        "input_boolean.humsienk_zonmodus": "on" if zon else "off",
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
    )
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
    # 90 %: 0,29 laden om op 0,39 te ontladen loont (0,29 / 0,85 + 0,03 = 0,37)
    assert run(winterdag(), soc=90, uur=11)[0] == "laden"


def test_overdag_vasthouden_als_bijladen_niet_loont():
    p = [0.26 if q < 24 else 0.33 if q < 68 or q >= 80 else 0.39 for q in range(96)]
    # dag 0,33; 0,33 / 0,85 + 0,03 = 0,42 > piek 0,39
    assert run(p, soc=90, uur=11)[0] == "vasthouden"


def test_vol_dan_niet_laden():
    assert run(winterdag(), soc=100, uur=2)[0] == "vasthouden"


def test_vlakke_prijzen_niet_laden():
    assert run([0.20] * 96, soc=20, uur=2)[0] != "laden"


def test_kleine_spreiding_niet_laden():
    # 0,26 vs 0,30: 0,26 / 0,85 + 0,03 = 0,336 > 0,30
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
    (4, 20, "laden"),           # 04:00, 0,394: goedkoopste uren; piek 0,528 >= 0,394 / 0,85 + 0,03
    (17, 90, "zelfverbruik"),   # 17:00, 0,527: piek
    (10, 100, "vasthouden"),    # 10:00, vol
    (20, 80, "zelfverbruik"),   # 20:00, 0,510 >= 0,494
    (21, 80, "vasthouden"),     # 21:00, 0,479 < 0,394 / 0,85 + 0,03 = 0,494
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
    assert gem / 0.85 + 0.03 <= sum(ontladen) / len(ontladen)
    # laden alleen onder het daggemiddelde
    assert max(geladen) < sum(p) / len(p)
    # piek 17:00-18:00 lokaal (kwartier 68-71) wordt gedekt
    assert all(standen[q] == "zelfverbruik" for q in range(68, 72))
    # geen laden tijdens de middagpiek
    assert all(s != "laden" for s in standen[60:84])
