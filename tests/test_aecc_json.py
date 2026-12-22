"""Offline tests voor scripts/aecc_json.py tegen een nagebootste JSON-API."""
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


def test_get_reads_all_slots(fake_server, monkeypatch):
    run(monkeypatch, "get")
    assert set(range(3003, 3019)) <= set(fake_server[0]["RegControlAddr"])


@pytest.mark.parametrize("args", [("custom", "400"), ("zelf",), ("dal",), ("ai",), ("set",)])
def test_alles_behalve_get_geweigerd(args):
    r = subprocess.run([sys.executable, str(SCRIPT), "127.0.0.1", *args],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0


def test_script_bevat_geen_set():
    assert '"Set"' not in SCRIPT.read_text(encoding="utf-8")
