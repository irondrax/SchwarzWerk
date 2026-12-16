import hashlib
import io
import json
import socket
import zipfile

import pytest

from schwarzwerk import updater
from schwarzwerk.offline import NetworkBlockedError, allow_update_hosts, block_network


def _release(tag):
    return json.dumps({"tag_name": tag, "body": "Neu", "assets": [
        {"name": "SchwarzWerk-Windows.zip", "browser_download_url": "https://github.com/x.zip"},
        {"name": "SchwarzWerk-Windows.zip.sha256", "browser_download_url": "https://github.com/x.sha256"}]}).encode()


def test_version_compare(monkeypatch):
    monkeypatch.setattr(updater, "__version__", "0.1.0")
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: _release("v0.1.0"))
    assert updater.check() is None
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: _release("v0.2.0"))
    info = updater.check()
    assert info.version == "0.2.0" and info.sha_url


def test_checksum_mismatch_aborts(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SchwarzWerk.exe", b"x")
    blob = buf.getvalue()
    monkeypatch.setattr(updater, "is_frozen", lambda: True)
    monkeypatch.setattr(updater, "_download", lambda url, progress=None, timeout=60: blob)
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: b"0" * 64)
    info = updater.UpdateInfo("9.9", "", "https://github.com/x.zip", "https://github.com/x.sha256")
    with pytest.raises(RuntimeError, match="Prüfsumme"):
        updater.download_and_install(info)
    assert hashlib.sha256(blob).hexdigest() != "0" * 64


def test_only_github_allowed_during_update():
    block_network()
    with allow_update_hosts():
        with pytest.raises(NetworkBlockedError):
            socket.getaddrinfo("example.com", 443)
    with pytest.raises(NetworkBlockedError):
        socket.getaddrinfo("api.github.com", 443)  # außerhalb der Update-Prüfung gesperrt


def test_update_script_never_mirrors(tmp_path):
    """Regression: /MIR hätte alle fremden Dateien im Programmordner (z. B. Downloads) gelöscht."""
    from pathlib import Path
    script = updater.update_script(Path("C:/tmp/neu"), Path("C:/Users/x/Downloads"), 1234, Path("C:/tmp"))
    assert "/MIR" not in script.upper() and "/PURGE" not in script.upper()
    assert " /E " in script


def test_find_app_root(tmp_path):
    (tmp_path / "a" / "SchwarzWerk").mkdir(parents=True)
    (tmp_path / "a" / "SchwarzWerk" / "SchwarzWerk.exe").write_bytes(b"x")
    assert updater.find_app_root(tmp_path / "a") == tmp_path / "a" / "SchwarzWerk"
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "SchwarzWerk.exe").write_bytes(b"x")
    assert updater.find_app_root(tmp_path / "b") == tmp_path / "b"
    (tmp_path / "c").mkdir()
    with pytest.raises(RuntimeError):
        updater.find_app_root(tmp_path / "c")


def test_download_reports_progress_and_can_cancel(monkeypatch):
    """Der Download meldet laufend den Fortschritt und lässt sich abbrechen."""
    import io

    class FakeResp(io.BytesIO):
        def __init__(self, data):
            super().__init__(data)
            self.headers = {"Content-Length": str(len(data))}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    data = b"x" * (3 * 64 * 1024 + 10)
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, timeout=0: FakeResp(data))
    seen = []
    out = updater._download("https://github.com/x.zip", lambda d, t: seen.append((d, t)))
    assert out == data
    assert seen[-1] == (len(data), len(data)) and len(seen) >= 3
    with pytest.raises(updater.UpdateCancelled):
        updater._download("https://github.com/x.zip", lambda d, t: False)


def test_console_update_script_shows_progress():
    from pathlib import Path
    script = updater.update_script(Path("C:/tmp/neu"), Path("C:/App"), 1, Path("C:/tmp"))
    assert "/ETA" in script and "/MIR" not in script.upper()
    assert "wird aktualisiert" in script
