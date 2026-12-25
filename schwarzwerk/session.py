"""Bearbeitungsstand speichern und später weitermachen.

Zwei Wege:
- automatisch je Dokument in %LOCALAPPDATA%\\SchwarzWerk\\sitzungen\\ (Schlüssel = Pfad des Dokuments),
- als Projektdatei *.swproj an einem frei gewählten Ort.

Achtung Datenschutz: Ein Stand enthält die gefundenen Daten (Namen, Adressen …) UNVERSCHLÜSSELT,
dazu das Analyse-Zwischenergebnis (Text mit Wortpositionen), damit Scans nicht erneut erkannt werden müssen.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import pymupdf as fitz

FORMAT = 1
PROJECT_EXT = ".swproj"
# Erhöhen, sobald sich Wortliste oder Texterkennung ändern: ältere Stände werden dann neu gelesen (Haken, Farben und
# Bereiche bleiben erhalten). 2 = seit 0.8.4 (kurze Wörter, gedrehte Seiten, farbiger Text),
# 3 = seit 0.8.5 (keine Fantasiewörter mehr aus Farbrauschen)
ANALYSIS_VERSION = 3


# ------------------------------------------------------------------ Ablage
def sessions_dir() -> Path:
    env = os.environ.get("SCHWARZWERK_SESSION_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "SchwarzWerk" / "sitzungen"


def _norm_path(doc_path: str) -> str:
    p = str(Path(doc_path).resolve())
    return p.lower() if os.name == "nt" else p


def auto_path(doc_path: str) -> Path:
    key = hashlib.sha256(_norm_path(doc_path).encode("utf-8")).hexdigest()[:20]
    return sessions_dir() / f"{key}.json"


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def save_file(path: str | Path, data: dict) -> None:
    """Atomar schreiben (erst temporär, dann ersetzen)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".sw-tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def load_file(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != FORMAT or "doc" not in data:
        raise ValueError("Keine gültige SchwarzWerk-Projektdatei.")
    return data


def load_auto(doc_path: str) -> dict | None:
    f = auto_path(doc_path)
    try:
        return load_file(f) if f.is_file() else None
    except (OSError, ValueError):
        return None


def delete_auto(doc_path: str) -> None:
    f = auto_path(doc_path)
    if f.is_file():
        f.unlink()


def summary(data: dict) -> str:
    """Kurzbeschreibung für Startseite/Rückfrage: „gemerkt heute 14:32 · 12 Treffer“."""
    from .widgets import relative_time
    n = len(data.get("state", {}).get("findings", {}))
    when = relative_time(data.get("saved_at"))
    return f"Stand gemerkt {when} · {n} Treffer".replace("  ", " ")


# ------------------------------------------------------------------ Stand bauen / anwenden
def build(win) -> dict:
    """Aktuellen Bearbeitungsstand des Hauptfensters zusammenstellen."""
    from . import __version__
    doc = win.doc
    st = os.stat(win.path)
    data = {
        "format": FORMAT,
        "app": __version__,
        "saved_at": datetime.now().isoformat(timespec="minutes"),
        "doc": {"path": str(Path(win.path).resolve()), "name": Path(win.path).name, "size": st.st_size,
                # Prüfsumme von der Analyse: zu diesem Inhalt gehören die Positionen
                "sha256": getattr(doc, "sha256", "") or file_sha256(win.path)},
        "state": {
            "findings": dict(win.findings),
            "checked": dict(win.checked),
            "groups_on": dict(win.groups_on),
            "areas": [[int(p), r.x0, r.y0, r.x1, r.y1] for p, r in win.areas],
            "term_colors": dict(win.term_colors),
            "unsure": sorted(t for t in win.unsure if t in win.findings),
        },
        "view": {"page": max(0, getattr(win.view, "_page", 0))},
    }
    if doc is not None and doc.is_pdf_like and doc.analysis is not None:
        data["analysis"] = doc.analysis.to_dict()
        data["analysis_version"] = ANALYSIS_VERSION
    return data


def usable_analysis(data: dict | None) -> dict | None:
    """Gespeichertes Leseergebnis, sofern es mit dieser Programmversion entstanden ist."""
    if data and data.get("analysis_version") == ANALYSIS_VERSION:
        return data.get("analysis")
    return None


def apply(win, data: dict, include_areas: bool = True) -> None:
    """Gespeicherten Stand auf das (frisch geladene) Dokument anwenden."""
    st = data.get("state", {})
    win.findings = dict(st.get("findings", {}))
    win.checked = {t: bool(st.get("checked", {}).get(t, True)) for t in win.findings}
    win.groups_on.update({g: bool(v) for g, v in st.get("groups_on", {}).items()})
    win.term_colors = {t: c for t, c in st.get("term_colors", {}).items() if t in win.findings}
    win.unsure = {t for t in st.get("unsure", []) if t in win.findings}
    if data.get("analysis_version") != ANALYSIS_VERSION or not include_areas:
        _refresh_signatures(win)
    win.areas = ([(int(a[0]), fitz.Rect(a[1], a[2], a[3], a[4])) for a in st.get("areas", [])]
                 if include_areas else [])


def _refresh_signatures(win) -> None:
    """Nach erneutem Lesen gelten die neuen Unterschrifts-Vorschläge. Haken bleiben nur, wenn die Anzahl gleich ist."""
    old = [t for t, c in win.findings.items() if c == "UNTERSCHRIFT"]
    new = win.doc.signature_terms() if win.doc else []
    keep = {t: win.checked.get(t, True) for t in old} if len(old) == len(new) else {}
    for t in old:
        win.findings.pop(t)
        win.checked.pop(t, None)
    for t in new:
        win.findings[t] = "UNTERSCHRIFT"
        win.checked[t] = keep.get(t, True)


def merge_new(win, findings: list) -> int:
    """Neu gefundene Daten zum wiederhergestellten Stand hinzunehmen (sichere aktiv). Gibt die Anzahl zurück."""
    from . import detect
    n = 0
    for f in detect.unique_terms(findings):
        if f.text not in win.findings:
            win.findings[f.text] = f.category
            win.checked[f.text] = f.sure
            if not f.sure:
                win.unsure.add(f.text)
            n += 1
    return n


def matches(data: dict, doc_path: str) -> bool:
    """Ist das Dokument unverändert seit dem Speichern des Stands?"""
    try:
        return file_sha256(doc_path) == data.get("doc", {}).get("sha256")
    except OSError:
        return False
