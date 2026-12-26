"""Updates nur als Hotfix: Es werden ausschließlich geänderte Programmdateien geladen (wenige KB),
nie das ganze Programm. Jeder Hotfix ist mit SHA-256 geprüft und gilt nur für die Basisversion, auf der
er gebaut wurde. Größere Versionen installiert der Nutzer selbst von Hand.

Keine Dokumentdaten werden übertragen; es wird nur das Hotfix-Paket von GitHub geladen.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import overlay_loader

from . import __version__
from .offline import allow_update_hosts

REPO = "irondrax/SchwarzWerk"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PROJECT_PAGE = f"https://github.com/{REPO}"
RELEASE_PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET = "SchwarzWerk-Hotfix.zip"
HEADERS = {"User-Agent": "SchwarzWerk-Updater", "Accept": "application/vnd.github+json"}


@dataclass
class UpdateInfo:
    version: str
    notes: str
    zip_url: str | None
    sha_url: str | None
    manual: bool = False   # neue Hauptversion: nicht automatisch, nur Hinweis mit Download-Seite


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


def _read_hotfix(blob: bytes) -> dict:
    """hotfix.json aus dem Paket lesen und die Dateien prüfen."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        manifest = json.loads(z.read("hotfix.json").decode("utf-8"))
        for name, digest in manifest["files"].items():
            p = Path(name)
            if p.is_absolute() or ".." in p.parts or p.parts[:1] != ("schwarzwerk",) or p.suffix != ".py":
                raise RuntimeError("Ungültiger Inhalt im Hotfix.")
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise RuntimeError(f"Prüfsumme von {name} stimmt nicht.")
    return manifest


def check() -> UpdateInfo | None:
    """Neuere Version (Hotfix oder neue Hauptversion) oder None."""
    try:
        data = json.loads(_get(API))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # noch kein Release
            return None
        raise
    tag = data.get("tag_name", "")
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
    if ASSET not in assets:
        # Vollständige Version ohne Hotfix-Paket: nur hinweisen, sonst hieße es fälschlich „neueste Version“
        if _ver(tag) > _ver(overlay_loader.CURRENT or __version__):
            return UpdateInfo(tag.lstrip("vV"), data.get("body") or "", None, None, manual=True)
        return None
    manifest = _read_hotfix(_download(assets[ASSET], timeout=30))
    current = overlay_loader.CURRENT or __version__
    if _ver(manifest["version"]) <= _ver(current):
        return None
    if manifest["base"] != overlay_loader.BASE:
        # Hotfix passt nicht zu dieser Basisversion: keine automatische Installation
        return UpdateInfo(tag.lstrip("vV"), data.get("body") or "", None, None, manual=True)
    return UpdateInfo(manifest["version"], data.get("body") or "", assets[ASSET],
                      assets.get(ASSET + ".sha256"))


def explain(e: BaseException) -> str:
    """Fehler in verständlichen Worten; sonst der ursprüngliche Text."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return "GitHub nimmt gerade keine weiteren Anfragen an. Versuchen Sie es in einer Stunde noch einmal."
        return f"GitHub antwortet mit einem Fehler ({e.code}). Versuchen Sie es später noch einmal."
    if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return "GitHub ist nicht erreichbar. Prüfen Sie Ihre Internetverbindung und versuchen Sie es noch einmal."
    return str(e)


def is_frozen() -> bool:
    import sys
    return getattr(sys, "frozen", False)


def download_and_install(info: UpdateInfo, status=None) -> None:
    """Lädt den Hotfix, prüft ihn und legt die geänderten Dateien in den Hotfix-Ordner.
    Beim nächsten Start werden sie verwendet. status(phase, anteil, text) meldet den Fortschritt."""
    def say(phase, frac, text):
        return status(phase, frac, text) if status else True

    if not info.zip_url or not info.sha_url:
        raise RuntimeError("Das Release enthält kein Hotfix-Paket.")

    def dl_progress(done, total):
        frac = (done / total) if total else None
        text = f"{done / 1024:.0f} KB von {total / 1024:.0f} KB" if total else f"{done / 1024:.0f} KB"
        return say("download", frac, text)

    try:
        blob = _download(info.zip_url, dl_progress, timeout=60)
    except UpdateCancelled:
        raise RuntimeError("Update abgebrochen.")
    say("verify", None, "Prüfe Prüfsumme …")
    expected = _get(info.sha_url).decode().split()[0].lower()
    if hashlib.sha256(blob).hexdigest().lower() != expected:
        raise RuntimeError("Prüfsumme stimmt nicht – Download beschädigt oder manipuliert. Update abgebrochen.")
    say("install", None, "Übernehme den Hotfix …")
    manifest = _read_hotfix(blob)
    if manifest["base"] != overlay_loader.BASE:
        raise RuntimeError("Der Hotfix passt nicht zu dieser Programmversion.")

    target = overlay_loader.overlay_dir()
    staging = target.with_name(target.name + ".neu")
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in manifest["files"]:
            z.extract(name, staging)
        (staging / "hotfix.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    # Alten Hotfix ersetzen: nur dieser Ordner wird berührt
    shutil.rmtree(target, ignore_errors=True)
    staging.rename(target)
