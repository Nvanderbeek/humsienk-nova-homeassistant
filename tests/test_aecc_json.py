"""Offline tests for scripts/aecc_json.py against a fake JSON-API server."""
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "aecc_json.py"
sys.path.insert(0, str(SCRIPT.parent))
import aecc_json  # noqa: E402, RUF100


@pytest.fixture
def fake_server(monkeypatch):
    """Accept one connection, record the request, answer with a JSON object."""
    received = []
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        with conn:
            buf = b""
            while not buf.endswith(b"\n"):
                buf += conn.recv(4096)
            received.append(json.loads(buf))
            conn.sendall(b'{"Result":"OK"}')
        srv.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(aecc_json, "PORT", port)
    return received


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["aecc_json.py", "127.0.0.1", *args])
    aecc_json.main()


def test_get_reads_only(fake_server, monkeypatch, capsys):
    run(monkeypatch, "get")
    req = fake_server[0]
    assert "Set" not in req
    assert req["Get"] == "Energycontrolparameters"
    assert "OK" in capsys.readouterr().out


@pytest.mark.parametrize("asked,expected", [(5000, 800), (-5000, -800), (300, 300)])
def test_custom_is_clamped(fake_server, monkeypatch, asked, expected):
    run(monkeypatch, "custom", str(asked))
    info = fake_server[0]["SetControlInfo"]
    assert info["3003"].split(",")[3] == str(expected)
    assert info["3039"] == "800"


ALLOWED = {"3000", "3020", "3021", "3022", "3023", "3024", "3026", "3029", "3030", "3039",
           *(str(r) for r in range(3003, 3019))}


@pytest.mark.parametrize("args", [("custom", "400"), ("custom", "-800"), ("custom", "0"), ("zelf",), ("dal",),
                                  ("dal", "06:00")])
def test_set_actions_are_safe(fake_server, monkeypatch, args):
    run(monkeypatch, *args)
    info = fake_server[0]["SetControlInfo"]
    assert set(info) <= ALLOWED
    assert info["3021"] == "0", "AI-planning (3021) mag nooit aan"
    assert int(info["3039"]) <= 800
    for reg in range(3003, 3019):
        slot = info[str(reg)].split(",")
        assert abs(int(slot[3])) <= 800
    # slots 2-16 altijd leeg, zodat geen cloudplan achterblijft
    for reg in range(3004, 3019):
        assert info[str(reg)].startswith("0,"), reg


def test_get_reads_all_slots(fake_server, monkeypatch):
    run(monkeypatch, "get")
    assert set(range(3003, 3019)) <= set(fake_server[0]["RegControlAddr"])


@pytest.mark.parametrize("action", ["ai", "write"])
def test_ai_and_unknown_refused(action):
    r = subprocess.run([sys.executable, str(SCRIPT), "127.0.0.1", action],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0


def test_dal_is_app_like_troughs_slot(fake_server, monkeypatch):
    """dal: auto-modus met Zero Feeder-in en een dalslot zoals de app; geen vermogen, AI uit, 3039 = 800."""
    run(monkeypatch, "dal")
    info = fake_server[0]["SetControlInfo"]
    assert info["3020"] == "3" and info["3022"] == "1" and info["3021"] == "0"
    assert info["3039"] == "800"
    slot = info["3003"].split(",")
    assert slot[0] == "1" and slot[1:3] == ["00:00", "23:59"]
    assert slot[3] == "0", "dal mag geen vermogen opgeven"
    assert slot[4] == str(aecc_json.NETGRENS_W) and slot[5] == "1"
    assert slot[9] == "100" and int(slot[10]) >= 10


@pytest.mark.parametrize("arg", ["2500", "-800", "25:00", "5:45", "05:45x", "00:00"])
def test_dal_refuses_power_and_bad_times(arg):
    r = subprocess.run([sys.executable, str(SCRIPT), "127.0.0.1", "dal", arg],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0
    assert "geen vermogen" in r.stderr


def test_dal_with_end_time(fake_server, monkeypatch):
    """dal HH:MM: zelfde dalslot, alleen de eindtijd verschuift; nog steeds geen vermogen."""
    run(monkeypatch, "dal", "05:45")
    info = fake_server[0]["SetControlInfo"]
    slot = info["3003"].split(",")
    assert slot[0] == "1" and slot[1:3] == ["00:00", "05:45"] and slot[3] == "0"
    assert info["3021"] == "0" and info["3039"] == "800"
    for reg in range(3004, 3019):
        assert info[str(reg)].startswith("0,"), reg


def test_overschot_is_troughs_slot_zonder_netafname(fake_server, monkeypatch):
    """overschot: dalslot de hele dag, vermogen 0 en netgrens 0 W; AI uit, 3039 = 800, slots 2-16 leeg."""
    run(monkeypatch, "overschot")
    info = fake_server[0]["SetControlInfo"]
    assert info["3020"] == "3" and info["3022"] == "1" and info["3021"] == "0"
    assert info["3039"] == "800"
    slot = info["3003"].split(",")
    assert slot[0] == "1" and slot[1:3] == ["00:00", "23:59"]
    assert slot[3] == "0" and slot[4] == "0" and slot[5] == "1"
    assert slot[9] == "100" and int(slot[10]) >= 10
    for reg in range(3004, 3019):
        assert info[str(reg)].startswith("0,"), reg


@pytest.mark.parametrize("arg", ["800", "-800", "05:45"])
def test_overschot_weigert_argumenten(arg):
    r = subprocess.run([sys.executable, str(SCRIPT), "127.0.0.1", "overschot", arg],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0 and "geen argumenten" in r.stderr
