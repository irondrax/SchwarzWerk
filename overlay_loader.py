"""Hotfix-Overlay: lädt geänderte Programmdateien aus einem Benutzerordner, bevor das gebündelte Programm startet.

Ein Hotfix enthält nur die geänderten Python-Dateien des Pakets `schwarzwerk` (wenige KB), keine
Modelle und keine Programmbibliotheken. Er gilt nur für die Basisversion, auf der er gebaut wurde
(`base` in hotfix.json). Ohne passenden Hotfix startet das gebündelte Programm wie bisher.

Start ohne Hotfix (z. B. nach einem Fehler): SchwarzWerk.exe --ohne-hotfix
"""
from __future__ import annotations

import importlib.abc
import importlib.util
import json
import os
import sys
from pathlib import Path

PKG = "schwarzwerk"
MANIFEST = "hotfix.json"
NO_HOTFIX_FLAG = "--ohne-hotfix"
BASE: str | None = None      # Version des gebündelten Programms
CURRENT: str | None = None   # Version, die gerade läuft (Hotfix oder Basis)


def overlay_dir() -> Path:
    env = os.environ.get("SCHWARZWERK_HOTFIX_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "SchwarzWerk" / "hotfix"


def read_manifest(d: Path) -> dict | None:
    try:
        data = json.loads((d / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class _OverlayFinder(importlib.abc.MetaPathFinder):
    """Findet Module des Pakets zuerst im Hotfix-Ordner; alles andere bleibt beim Standardweg."""

    def __init__(self, root: Path, fallback_path: list[str] | None = None):
        self.root = root
        self.fallback_path = list(fallback_path or [])  # Ort des gebündelten Pakets

    def find_spec(self, fullname, path=None, target=None):
        if fullname != PKG and not fullname.startswith(PKG + "."):
            return None
        rel = Path(*fullname.split("."))
        pkg_init = self.root / rel / "__init__.py"
        if pkg_init.is_file():
            # Erst im Hotfix suchen, dann im gebündelten Programm (Module, die der Hotfix nicht enthält)
            return importlib.util.spec_from_file_location(
                fullname, pkg_init, submodule_search_locations=[str(self.root / rel), *self.fallback_path])
        module = self.root / (str(rel) + ".py")
        if module.is_file():
            return importlib.util.spec_from_file_location(fullname, module)
        return None


def activate(argv: list[str]) -> str:
    """Aktiviert einen passenden Hotfix und gibt die laufende Version zurück."""
    global BASE, CURRENT
    import schwarzwerk  # gebündelte Version (noch ohne Hotfix)
    BASE = CURRENT = schwarzwerk.__version__
    bundled_path = list(getattr(schwarzwerk, "__path__", []))
    if NO_HOTFIX_FLAG in argv:
        return CURRENT
    d = overlay_dir()
    manifest = read_manifest(d)
    if not manifest or manifest.get("base") != BASE or not (d / PKG).is_dir():
        return CURRENT
    # Bereits geladene (gebündelte) Module entfernen, damit der Hotfix gilt
    for name in list(sys.modules):
        if name == PKG or name.startswith(PKG + "."):
            del sys.modules[name]
    sys.meta_path.insert(0, _OverlayFinder(d, bundled_path))
    CURRENT = str(manifest.get("version") or BASE)
    return CURRENT


def deactivate() -> None:
    """Hotfix abschalten (z. B. wenn der Start damit scheitert): gebündeltes Programm verwenden."""
    global CURRENT
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _OverlayFinder)]
    for name in list(sys.modules):
        if name == PKG or name.startswith(PKG + "."):
            del sys.modules[name]
    CURRENT = BASE
