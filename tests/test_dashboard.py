"""Bewaakt het dashboard: het toont alleen entiteiten uit het leespakket en bedient niets anders dan het leesscript."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboards" / "humsienk.yaml"
PACKAGE = ROOT / "packages" / "humsienk.yaml"
TOEGESTANE_ACTIES = {"script.humsienk_ems_uitlezen"}


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda loader, node: "secret")


def slug(naam):
    return re.sub(r"[^a-z0-9]+", "_", naam.lower()).strip("_")


def pakket_entiteiten():
    pkg = yaml.load(PACKAGE.read_text(encoding="utf-8"), Loader=Loader)
    ids = {f"sensor.{slug(s['name'])}" for hub in pkg["modbus"] for s in hub["sensors"]}
    for blok in pkg["template"]:
        for soort in ("sensor", "binary_sensor"):
            ids |= {f"{soort}.{slug(s['name'])}" for s in blok.get(soort, [])}
    ids |= {f"sensor.{slug(s['name'])}" for s in pkg.get("sensor", [])}
    ids |= {f"sensor.{k}" for k in pkg.get("utility_meter", {})}
    ids |= {f"input_boolean.{k}" for k in pkg.get("input_boolean", {})}
    ids |= {f"script.{k}" for k in pkg.get("script", {})}
    return ids


def doorloop(knoop):
    if isinstance(knoop, dict):
        yield knoop
        for v in knoop.values():
            yield from doorloop(v)
    elif isinstance(knoop, list):
        for v in knoop:
            yield from doorloop(v)


def dashboard():
    return yaml.safe_load(DASHBOARD.read_text(encoding="utf-8"))


def test_alle_entiteiten_bestaan_in_het_leespakket():
    bekend = pakket_entiteiten()
    tekst = DASHBOARD.read_text(encoding="utf-8")
    gebruikt = set(re.findall(r"\b(?:sensor|binary_sensor|input_boolean|script)\.humsienk_[a-z0-9_]+", tekst))
    assert gebruikt, "dashboard gebruikt geen Humsienk-entiteiten"
    assert gebruikt <= bekend, f"onbekende entiteiten: {sorted(gebruikt - bekend)}"


def test_alleen_het_leesscript_is_te_bedienen():
    for knoop in doorloop(dashboard()):
        for sleutel in ("perform_action", "service", "action"):
            waarde = knoop.get(sleutel)
            if sleutel == "action" and waarde in {None, "none", "more-info", "perform-action", "navigate"}:
                continue
            if waarde is not None:
                assert waarde in TOEGESTANE_ACTIES, f"niet toegestane actie: {waarde}"


def test_leesscript_vraagt_bevestiging():
    for knoop in doorloop(dashboard()):
        if knoop.get("perform_action") in TOEGESTANE_ACTIES:
            assert knoop.get("confirmation"), "leesscript zonder bevestiging"


def test_geen_sturing_of_modbus_schrijven():
    tekst = DASHBOARD.read_text(encoding="utf-8")
    for verboden in ("humsienk_sturing", "humsienk_ems_laden", "humsienk_ems_vasthouden",
                     "humsienk_ems_zelfverbruik", "write_register", "write_coil", "aecc_json"):
        assert verboden not in tekst
