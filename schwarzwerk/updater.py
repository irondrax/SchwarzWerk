"""Update-Funktion: prüft GitHub-Releases, lädt das ZIP, prüft SHA-256 und installiert.

Es wird nur die Versionsabfrage/der Download durchgeführt – keine Dokumentdaten verlassen den PC.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .offline import allow_update_hosts

REPO = "irondrax/SchwarzWerk"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "SchwarzWerk-Windows.zip"
HEADERS = {"User-Agent": "SchwarzWerk-Updater", "Accept": "application/vnd.github+json"}


@dataclass
class UpdateInfo:
    version: str
    notes: str
    zip_url: str
    sha_url: str | None


def _ver(v: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in v.lstrip("vV").split("."))


def _get(url: str, timeout: int = 30) -> bytes:
    with allow_update_hosts():
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
            return r.read()


class UpdateCancelled(Exception):
    pass


def _download(url: str, progress=None, timeout: int = 60) -> bytes:
    """Streamt die Datei in Blöcken. progress(geladen, gesamt) wird laufend aufgerufen;
    liefert progress False, wird abgebrochen."""
    with allow_update_hosts():
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
            total = int(r.headers.get("Content-Length") or 0)
            buf = bytearray()
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                buf.extend(chunk)
                if progress and progress(len(buf), total) is False:
                    raise UpdateCancelled()
            return bytes(buf)


def check() -> UpdateInfo | None:
    """Neuere Version zurückgeben oder None."""
    try:
        data = json.loads(_get(API))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # noch kein Release veröffentlicht
            return None
        raise
    tag = data.get("tag_name", "")
    if _ver(tag) <= _ver(__version__):
        return None
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
    if ASSET not in assets:
        return None
    return UpdateInfo(tag.lstrip("vV"), data.get("body") or "", assets[ASSET], assets.get(ASSET + ".sha256"))


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def find_app_root(extracted: Path) -> Path:
    """ZIP kann die Programmdateien direkt oder in einem Unterordner 'SchwarzWerk' enthalten."""
    for cand in (extracted, extracted / "SchwarzWerk"):
        if (cand / "SchwarzWerk.exe").exists():
            return cand
    raise RuntimeError("Update-Paket unvollständig (SchwarzWerk.exe fehlt).")


def update_script(src: Path, app_dir: Path, pid: int, tmp: Path) -> str:
    """Hilfsskript: wartet auf das Programmende, kopiert die neuen Dateien und startet neu.
    WICHTIG: nur überschreiben/ergänzen (/E) – niemals /MIR, das würde fremde Dateien im Ordner löschen."""
    return ("@echo off\r\n"
            "title SchwarzWerk wird aktualisiert\r\n"
            "echo.\r\n"
            "echo  SchwarzWerk wird aktualisiert. Bitte dieses Fenster nicht schliessen.\r\n"
            "echo.\r\n"
            ":warten\r\n"
            f'tasklist /FI "PID eq {pid}" | find "{pid}" >nul && (timeout /t 1 >nul & goto warten)\r\n'
            "echo  Programm beendet. Dateien werden kopiert:\r\n"
            f'robocopy "{src}" "{app_dir}" /E /ETA /R:5 /W:1 /NP\r\n'
            "echo.\r\n"
            "echo  Fertig. SchwarzWerk wird neu gestartet ...\r\n"
            "timeout /t 2 >nul\r\n"
            f'start "" "{app_dir / "SchwarzWerk.exe"}"\r\n'
            f'rmdir /s /q "{tmp}"\r\n')


def download_and_install(info: UpdateInfo, status=None) -> None:
    """Lädt das Update, prüft die Prüfsumme und startet ein Hilfsskript, das nach dem
    Beenden des Programms die Dateien ersetzt und SchwarzWerk neu startet.

    status(phase, fraction, text) meldet den Fortschritt; fraction None = unbestimmt.
    status-Rückgabe False bricht ab (nur während des Herunterladens wirksam)."""
    def say(phase, frac, text):
        return status(phase, frac, text) if status else True

    if not is_frozen():
        raise RuntimeError("Automatische Updates sind nur in der installierten EXE-Version möglich.")
    if not info.sha_url:
        raise RuntimeError("Das Release enthält keine Prüfsumme – Update aus Sicherheitsgründen abgebrochen.")

    def dl_progress(done, total):
        mb = lambda b: f"{b / 1048576:.1f}"  # noqa: E731
        frac = (done / total) if total else None
        text = f"{mb(done)} von {mb(total)} MB" if total else f"{mb(done)} MB"
        return say("download", frac, text)

    try:
        blob = _download(info.zip_url, dl_progress, timeout=60)
    except UpdateCancelled:
        raise RuntimeError("Update abgebrochen.")
    say("verify", None, "Prüfe Prüfsumme …")
    expected = _get(info.sha_url).decode().split()[0].lower()
    if hashlib.sha256(blob).hexdigest().lower() != expected:
        raise RuntimeError("Prüfsumme stimmt nicht – Download beschädigt oder manipuliert. Update abgebrochen.")

    say("extract", None, "Entpacke Update …")
    tmp = Path(tempfile.mkdtemp(prefix="schwarzwerk_update_"))
    zpath = tmp / ASSET
    zpath.write_bytes(blob)
    new_dir = tmp / "neu"
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():  # Schutz vor Pfad-Tricks im ZIP
            if name.startswith(("/", "\\")) or ".." in Path(name).parts:
                raise RuntimeError("Ungültiger Inhalt im Update-Paket.")
        z.extractall(new_dir)
    src = find_app_root(new_dir)
    app_dir = Path(sys.executable).parent
    if not (app_dir / "_internal").is_dir():
        raise RuntimeError("Unerwartete Installation (Ordner „_internal“ fehlt neben SchwarzWerk.exe). "
                           "Bitte die neue Version manuell herunterladen.")
    script = tmp / "update.cmd"
    script.write_text(update_script(src, app_dir, os.getpid(), tmp),
                      encoding="mbcs" if os.name == "nt" else "utf-8")
    say("install", None, "Installation startet – SchwarzWerk wird gleich geschlossen.")
    # Sichtbares Konsolenfenster: zeigt die kopierten Dateien und den Fortschritt der Installation.
    subprocess.Popen(["cmd", "/c", str(script)], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                     close_fds=True)
