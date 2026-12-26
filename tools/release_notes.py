"""Schreibt den Abschnitt der aktuellen Version aus CHANGELOG.md als Text für das GitHub-Release.

Aufruf:  python tools/release_notes.py 0.8.7 NOTES.md
"""
import re
import sys
from pathlib import Path


def section(changelog: str, version: str) -> str:
    m = re.search(rf"^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not m or not m.group(1).strip():
        raise SystemExit(f"CHANGELOG.md hat keinen Abschnitt für {version}.")
    return m.group(1).strip()


if __name__ == "__main__":
    text = (Path(__file__).resolve().parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
    Path(sys.argv[2]).write_text(section(text, sys.argv[1]) + "\n", encoding="utf-8")
