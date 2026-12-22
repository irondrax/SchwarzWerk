import hashlib
import io
import json
import socket
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from schwarzwerk import updater
from schwarzwerk.offline import NetworkBlockedError, allow_update_hosts, block_network

ROOT = Path(__file__).resolve().parents[1]


def _hotfix_zip(version="0.7.2", base="0.7.1", files=None):
    files = files or {"schwarzwerk/detect.py": b"X = 1\n"}
    manifest = {"version": version, "base": base,
                "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hotfix.json", json.dumps(manifest))
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue()


def test_read_hotfix_accepts_valid_package():
    m = updater._read_hotfix(_hotfix_zip())
    assert m["version"] == "0.7.2"


@pytest.mark.parametrize("bad", ["../evil.py", "/abs.py", "schwarzwerk/x.exe", "other/x.py"])
def test_read_hotfix_rejects_bad_paths(bad):
    with pytest.raises(RuntimeError):
        updater._read_hotfix(_hotfix_zip(files={bad: b"x"}))


def test_read_hotfix_rejects_wrong_checksum():
    blob = bytearray(_hotfix_zip())
    manifest = {"version": "0.7.2", "base": "0.7.1", "files": {"schwarzwerk/detect.py": "0" * 64}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hotfix.json", json.dumps(manifest))
        z.writestr("schwarzwerk/detect.py", b"X = 1\n")
    with pytest.raises(RuntimeError, match="Prüfsumme"):
        updater._read_hotfix(buf.getvalue())
    assert blob  # Paket selbst unverändert gebaut


def test_check_ignores_same_or_older_version(monkeypatch):
    import overlay_loader
    monkeypatch.setattr(overlay_loader, "BASE", "0.7.1")
    monkeypatch.setattr(overlay_loader, "CURRENT", "0.7.1")
    release = json.dumps({"tag_name": "v0.7.1", "body": "", "assets": [
        {"name": "SchwarzWerk-Hotfix.zip", "browser_download_url": "https://github.com/h.zip"},
        {"name": "SchwarzWerk-Hotfix.zip.sha256", "browser_download_url": "https://github.com/h.sha256"}]}).encode()
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: release)
    monkeypatch.setattr(updater, "_download", lambda url, progress=None, timeout=60: _hotfix_zip(version="0.7.1"))
    assert updater.check() is None


def test_check_offers_hotfix_for_same_base(monkeypatch):
    import overlay_loader
    monkeypatch.setattr(overlay_loader, "BASE", "0.7.1")
    monkeypatch.setattr(overlay_loader, "CURRENT", "0.7.1")
    release = json.dumps({"tag_name": "v0.7.2", "body": "Fix", "assets": [
        {"name": "SchwarzWerk-Hotfix.zip", "browser_download_url": "https://github.com/h.zip"},
        {"name": "SchwarzWerk-Hotfix.zip.sha256", "browser_download_url": "https://github.com/h.sha256"}]}).encode()
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: release)
    monkeypatch.setattr(updater, "_download", lambda url, progress=None, timeout=60: _hotfix_zip())
    info = updater.check()
    assert info.version == "0.7.2" and info.zip_url and not info.manual


def test_check_flags_other_base_as_manual(monkeypatch):
    import overlay_loader
    monkeypatch.setattr(overlay_loader, "BASE", "0.6.3")
    monkeypatch.setattr(overlay_loader, "CURRENT", "0.6.3")
    release = json.dumps({"tag_name": "v0.7.2", "body": "", "assets": [
        {"name": "SchwarzWerk-Hotfix.zip", "browser_download_url": "https://github.com/h.zip"}]}).encode()
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: release)
    monkeypatch.setattr(updater, "_download", lambda url, progress=None, timeout=60: _hotfix_zip(base="0.7.1"))
    info = updater.check()
    assert info.manual and info.zip_url is None


def test_install_writes_only_changed_files(monkeypatch, tmp_path):
    import overlay_loader
    target = tmp_path / "hotfix"
    monkeypatch.setenv("SCHWARZWERK_HOTFIX_DIR", str(target))
    monkeypatch.setattr(overlay_loader, "BASE", "0.7.1")
    blob = _hotfix_zip()
    monkeypatch.setattr(updater, "_download", lambda url, progress=None, timeout=60: blob)
    monkeypatch.setattr(updater, "_get", lambda url, timeout=30: hashlib.sha256(blob).hexdigest().encode())
    info = updater.UpdateInfo("0.7.2", "", "https://github.com/h.zip", "https://github.com/h.sha256")
    updater.download_and_install(info)
    assert (target / "schwarzwerk" / "detect.py").read_text() == "X = 1\n"
    assert json.loads((target / "hotfix.json").read_text())["version"] == "0.7.2"
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == ["detect.py", "hotfix.json"]


def test_overlay_is_used_on_start(tmp_path):
    """Ein passender Hotfix ersetzt das Modul beim Start; --ohne-hotfix schaltet ihn ab."""
    d = tmp_path / "hotfix" / "schwarzwerk"
    d.mkdir(parents=True)
    (d / "__init__.py").write_text('__version__ = "0.7.1"\n')  # Paketkopf (gleiche Basis)
    (d / "detect.py").write_text("MARKER = 'hotfix'\n")
    from schwarzwerk import __version__ as base
    (tmp_path / "hotfix" / "hotfix.json").write_text(
        json.dumps({"version": "9.9.9", "base": base, "files": {}}))
    code = ("import sys, os; sys.path.insert(0, %r); import overlay_loader as o;"
            "print(o.activate(sys.argv)); import schwarzwerk.detect as d; print(d.MARKER)") % str(ROOT)
    env = {**__import__("os").environ, "SCHWARZWERK_HOTFIX_DIR": str(tmp_path / "hotfix")}
    run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert run.stdout.split() == ["9.9.9", "hotfix"], run.stderr
    run = subprocess.run([sys.executable, "-c", code.replace("sys.argv", "['x', '--ohne-hotfix']")],
                         env=env, capture_output=True, text=True)
    assert run.stdout.split()[0] == base, run.stderr


def test_download_reports_progress_and_can_cancel(monkeypatch):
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
    assert updater._download("https://github.com/x.zip", lambda d, t: seen.append((d, t))) == data
    assert seen[-1] == (len(data), len(data)) and len(seen) >= 3
    with pytest.raises(updater.UpdateCancelled):
        updater._download("https://github.com/x.zip", lambda d, t: False)


def test_only_github_allowed_during_update():
    block_network()
    with allow_update_hosts():
        with pytest.raises(NetworkBlockedError):
            socket.getaddrinfo("example.com", 443)
    with pytest.raises(NetworkBlockedError):
        socket.getaddrinfo("api.github.com", 443)


def _overlay(tmp_path, files):
    d = tmp_path / "hotfix" / "schwarzwerk"
    d.mkdir(parents=True)
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8")
    from schwarzwerk import __version__ as base
    (tmp_path / "hotfix" / "hotfix.json").write_text(json.dumps({"version": "9.9.9", "base": base, "files": {}}))
    return tmp_path / "hotfix", base


def test_partial_hotfix_still_finds_bundled_modules(tmp_path):
    """Regression 0.8.1: Hotfix mit __init__.py, aber ohne app.py -> 'No module named schwarzwerk.app'.
    Der Lader sucht fehlende Module jetzt im gebündelten Programm."""
    hot, base = _overlay(tmp_path, {"__init__.py": f'__version__ = "{base_v()}"\n', "detect.py": "MARKER = 'hf'\n"})
    code = ("import sys; sys.path.insert(0, %r); import overlay_loader as o; o.activate(['x']);"
            "import schwarzwerk.detect as d, schwarzwerk.engine as e; print(d.MARKER, e.__name__)") % str(ROOT)
    run = subprocess.run([sys.executable, "-c", code], env={**__import__("os").environ, "SCHWARZWERK_HOTFIX_DIR": str(hot)},
                         capture_output=True, text=True)
    assert run.stdout.split() == ["hf", "schwarzwerk.engine"], run.stderr


def test_full_set_works_even_with_old_loader(tmp_path):
    """Hotfix mit allen Dateien funktioniert auch mit dem Lader aus 0.8.0 (ohne Rückgriff aufs Programm)."""
    files = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "schwarzwerk").glob("*.py")}
    hot, base = _overlay(tmp_path, files)
    code = ("import sys, importlib.util; sys.path.insert(0, %r); import overlay_loader as o;"
            "import schwarzwerk;"
            "[sys.modules.pop(k) for k in list(sys.modules) if k.startswith('schwarzwerk')];"
            "sys.meta_path.insert(0, o._OverlayFinder(o.Path(%r)));"   # alter Lader: ohne fallback_path
            "import schwarzwerk.engine as e, schwarzwerk.app as a; print(e.__file__.startswith(%r))"
            ) % (str(ROOT), str(hot), str(hot))
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert run.stdout.strip() == "True", run.stderr


def test_deactivate_falls_back_to_bundled(tmp_path):
    hot, base = _overlay(tmp_path, {"__init__.py": f'__version__ = "{base_v()}"\n'})
    code = ("import sys; sys.path.insert(0, %r); import overlay_loader as o; o.activate(['x']);"
            "o.deactivate(); import schwarzwerk.detect as d; print(d.__file__.startswith(%r))") % (str(ROOT), str(ROOT))
    run = subprocess.run([sys.executable, "-c", code], env={**__import__("os").environ, "SCHWARZWERK_HOTFIX_DIR": str(hot)},
                         capture_output=True, text=True)
    assert run.stdout.strip() == "True", run.stderr


def base_v():
    from schwarzwerk import __version__
    return __version__


def test_full_release_without_hotfix_is_announced(monkeypatch):
    """Eine neue Vollversion ohne Hotfix-Paket darf nicht als „neueste Version“ gemeldet werden."""
    import overlay_loader
    monkeypatch.setattr(overlay_loader, "CURRENT", "0.8.4")
    for tag, new in (("v0.9.0", True), ("v0.8.4", False), ("v0.8.0", False)):
        release = json.dumps({"tag_name": tag, "body": "", "assets": []}).encode()
        monkeypatch.setattr(updater, "_get", lambda url, timeout=30, r=release: r)
        info = updater.check()
        assert (info is not None) == new
        if new:
            assert info.manual and info.version == "0.9.0"
