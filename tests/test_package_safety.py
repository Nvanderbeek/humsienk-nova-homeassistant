"""Bewaakt de veiligheidsregels uit README.md in de packages."""
import re
from pathlib import Path

import pytest
import yaml

PACKAGES = Path(__file__).resolve().parent.parent / "packages"
LEZEN = PACKAGES / "humsienk.yaml"
STUREN = PACKAGES / "humsienk_sturing.yaml"
ALL = [LEZEN, STUREN]


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda loader, node: f"<secret:{loader.construct_scalar(node)}>")


def load(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)


def test_no_writable_modbus_entities():
    for hub in load(LEZEN)["modbus"]:
        for kind in ("switches", "numbers", "selects", "climates", "fans", "lights", "covers"):
            assert kind not in hub, f"beschrijfbare Modbus-entiteit '{kind}' in hub {hub['name']}"


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.name)
def test_no_modbus_writes_at_all(path):
    """Sturing gaat alleen via de JSON-API (slot 3003); Modbus blijft alleen-lezen."""
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"modbus\.(write_register|write_coil)", text)


def test_hub_uses_secret_host():
    hub = next(h for h in load(LEZEN)["modbus"] if h["name"] == "humsienk")
    assert hub["host"].startswith("<secret:")


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.name)
def test_no_real_ip_addresses(path):
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", path.read_text(encoding="utf-8"))


def test_unique_ids_unique():
    ids = [s["unique_id"] for h in load(LEZEN)["modbus"] for s in h["sensors"]]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.name)
def test_input_numbers_bounded(path):
    for n in (load(path).get("input_number") or {}).values():
        assert n["min"] >= -800 and n["max"] <= 800


# dal: laden via een dalslot zonder vermogen; eindtijd mag (HH:MM,
# door aecc_json.py gecontroleerd), een vermogen niet.
# overschot: vast dalslot met netgrens 0 W, zonder argumenten.
SHELL = re.compile(
    r"^python3 /config/scripts/aecc_json\.py \{\{ ip \}\} "
    r"(get|zelf|overschot|dal|dal \{\{ eind \}\}|custom (-?\d+))$")


@pytest.mark.parametrize("path", ALL, ids=lambda p: p.name)
def test_shell_commands_only_safe_json_actions(path):
    for name, cmd in (load(path).get("shell_command") or {}).items():
        m = SHELL.match(cmd)
        assert m, f"{name}: onverwacht commando {cmd!r}"
        if m.group(2) is not None:
            assert abs(int(m.group(2))) <= 800, name


def test_read_package_sends_no_control():
    """Het lees-package mag alleen 'get' aanroepen."""
    for cmd in load(LEZEN).get("shell_command", {}).values():
        assert cmd.endswith(" get")


def test_sturing_off_by_default_and_gated():
    data = load(STUREN)
    assert "initial" not in data["input_boolean"]["humsienk_sturing"]
    for auto in data["automation"]:
        if auto["id"] == "humsienk_sturing_uit":
            continue
        conds = auto.get("conditions", [])
        assert any(c.get("entity_id") == "input_boolean.humsienk_sturing" and c.get("state") == "on"
                   for c in conds), auto["id"]


def doorloop(knoop):
    if isinstance(knoop, dict):
        yield knoop
        for v in knoop.values():
            yield from doorloop(v)
    elif isinstance(knoop, list):
        for v in knoop:
            yield from doorloop(v)


def test_read_package_automations_only_notify():
    """Automatiseringen in het lees-package sturen alleen meldingen; ze bedienen niets."""
    autos = load(LEZEN).get("automation", [])
    assert autos, "verwacht meldingen in het lees-package"
    for auto in autos:
        for knoop in doorloop(auto["actions"]):
            actie = knoop.get("action")
            if actie is not None:
                assert actie in ("<secret:humsienk_notify>", "persistent_notification.create"), (auto["id"], actie)


def test_energy_counters_read_only_sources():
    """kWh-tellers integreren alleen Humsienk-sensoren uit dit package."""
    for s in load(LEZEN).get("sensor", []):
        assert s["platform"] == "integration"
        assert s["source"].startswith("sensor.humsienk_")
        assert s["unit_prefix"] == "k"


def test_low_soc_alert():
    """Melding bij SOC < 9 % gedurende 5 minuten (app-slot 3003 heeft min SOC 3 %, 3023 = 10 %)."""
    auto = next(a for a in load(LEZEN)["automation"] if a["id"] == "humsienk_melding_soc_laag")
    trig = auto["triggers"][0]
    assert trig["entity_id"] == "sensor.humsienk_soc"
    assert trig["below"] == 9 and trig["for"] == "00:05:00"
    assert auto["actions"][0]["action"] == "<secret:humsienk_notify>"


def test_temperature_alert_threshold():
    """Melding boven 65 °C: boven de gemeten laadnachten (max 61,0 °C), zodat hij niet elke nacht afgaat."""
    auto = next(a for a in load(LEZEN)["automation"] if a["id"] == "humsienk_melding_temperatuur")
    assert auto["triggers"][0]["above"] == 65


def test_settings_sensors_read_only_and_slow():
    """Instellingen (laadstroom, netnorm, SOC-grenzen) alleen lezen, hooguit eens per 10 minuten."""
    instellingen = {41005, 41009, 41023, 41027, 39630, *range(41115, 41120)}
    sensors = [s for hub in load(LEZEN)["modbus"] for s in hub.get("sensors", [])]
    gevonden = {s["address"] for s in sensors if s["address"] in instellingen}
    assert gevonden == instellingen
    for s in sensors:
        if s["address"] in instellingen:
            assert s["input_type"] == "holding"
            assert s["scan_interval"] >= 600, s["name"]


def test_rte_counters_read_only_sources():
    """Weektellers voor de RTE tellen alleen de eigen kWh-tellers van dit package."""
    meters = load(LEZEN)["utility_meter"]
    assert {m["source"] for m in meters.values()} == {
        "sensor.humsienk_energie_uit_net_geladen", "sensor.humsienk_energie_geleverd_aan_huis"}
    assert {m["cycle"] for m in meters.values()} == {"weekly"}


def test_stand_volgen_geen_dubbele_commandos():
    """Alleen echte standwissels triggeren (geen attribuutwijzigingen), wachtrij van max 2, stil bij meer.
    De controle op 'al verstuurd' en 'laatste verzending < 10 min' staat in de acties (bij uitvoering),
    niet in de voorwaarden (die gelden al bij de trigger, vóór de wachtrij)."""
    auto = next(a for a in load(STUREN)["automation"] if a["id"] == "humsienk_stand_volgen")
    assert auto["mode"] == "queued" and auto["max"] == 2 and auto["max_exceeded"] == "silent"
    wissel = next(t for t in auto["triggers"] if t.get("id") == "wissel")
    assert "to" in wissel and wissel["to"] is None
    periodiek = [t for t in auto["triggers"] if t.get("id") == "periodiek"]
    assert sorted(t["minutes"] for t in periodiek) == ["37", "7"]
    check = auto["actions"][0]
    assert check["condition"] == "template"
    assert "verzonden_stand" in check["value_template"] and "last_triggered" in check["value_template"]
    assert auto["actions"][1]["action"] == "script.humsienk_stand_sturen"


def test_sturen_hooguit_twee_pogingen():
    """Bij een mislukt commando één herhaling na 15 s, nooit meer."""
    seq = load(STUREN)["script"]["humsienk_stand_sturen"]["sequence"]
    rep = next(stap["repeat"] for stap in seq if "repeat" in stap)
    assert "repeat.index >= 2" in rep["until"]
    assert rep["sequence"][0]["then"][0]["delay"] == "00:00:15"


def test_prijzen_morgen_pas_vanaf_14_uur():
    """Geen ERROR-regels in de log: de prijzen van morgen alleen na 14:00 opvragen."""
    entry = next(e for e in load(LEZEN)["template"]
                 if any(s.get("unique_id") == "humsienk_marktprijzen" for s in e.get("sensor", [])))
    acties = entry["actions"]
    assert acties[0]["variables"]["morgen"] == {}
    blok = next(a for a in acties if "if" in a)
    assert "now().hour >= 14" in blok["if"]
    assert blok["then"][0]["action"] == "energyzero.get_energy_prices"


def test_overschot_standaard_uit_en_alleen_bij_vasthouden():
    """Zon-overschot laden: eigen schakelaar zonder 'initial' (dus uit tot de handtest), alleen in de
    tak vasthouden, en de waakhond keurt laden van overschot bij vasthouden niet af (alleen ontladen)."""
    pkg = load(STUREN)
    b = pkg["input_boolean"]["humsienk_overschot_laden"]
    assert "initial" not in b
    seq = pkg["script"]["humsienk_stand_sturen"]["sequence"]
    rep = next(stap["repeat"] for stap in seq if "repeat" in stap)
    keuze = next(stap["choose"] for stap in rep["sequence"] if "choose" in stap)
    tak = next(c for c in keuze if "humsienk_ems_overschot" in str(c["sequence"]))
    assert "stand == 'vasthouden'" in tak["conditions"] and "humsienk_overschot_laden" in tak["conditions"]
    hond = next(a for a in pkg["automation"] if a["id"] == "humsienk_waakhond")
    vast = next(t for t in hond["triggers"] if "'vasthouden'" in t["value_template"])
    assert "not is_state('input_boolean.humsienk_overschot_laden', 'on')" in vast["value_template"]


def test_bewaker_overschot_schakelt_alleen_uit():
    """De bewaker zet bij laden uit het net of ontladen (2 min) de schakelaar uit, logt en meldt.
    Hij schrijft niets naar de batterij: geen shell_command, geen script, geen Modbus."""
    auto = next(a for a in load(STUREN)["automation"] if a["id"] == "humsienk_bewaker_overschot")
    ids = {t["id"] for t in auto["triggers"]}
    assert ids == {"net", "ontladen"}
    assert all(t["for"] == "00:02:00" and t["above"] == 100 for t in auto["triggers"])
    p1 = [t for t in auto["triggers"] if t["entity_id"] == "<secret:humsienk_p1_vermogen>"]
    assert p1 and p1[0]["id"] == "net"
    vw = {(c.get("entity_id"), c.get("state")) for c in auto["conditions"]}
    assert ("input_boolean.humsienk_overschot_laden", "on") in vw
    assert ("input_select.humsienk_verzonden_stand", "vasthouden") in vw
    acties = [k.get("action") for k in doorloop(auto["actions"]) if k.get("action")]
    assert acties == ["input_boolean.turn_off", "logbook.log", "<secret:humsienk_notify>"]
    assert auto["actions"][0]["target"]["entity_id"] == "input_boolean.humsienk_overschot_laden"
