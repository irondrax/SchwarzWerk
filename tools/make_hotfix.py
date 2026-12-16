"""Erstellt SchwarzWerk-Hotfix.zip mit ALLEN Python-Dateien des Pakets `schwarzwerk` (wenige hundert KB).

Warum alle und nicht nur die geänderten: Der Lader der Version 0.8.0 lenkt das ganze Paket auf den
Hotfix-Ordner um, sobald `__init__.py` darin liegt. Fehlende Module (z. B. `schwarzwerk.app`) würden dann
nicht mehr gefunden und das Programm startete nicht. Ein vollständiger Satz funktioniert mit jedem Lader.
Ein Hotfix wird nur erzeugt, wenn sich seit der Basis etwas geändert hat.

Basis = Commit, der zuletzt tools/hotfix_base.txt geändert hat (dort steht die Version des gebauten Programms).
Aufruf (im Repository-Ordner, mit vollständiger Git-Historie):  python tools/make_hotfix.py
Ausgabe: SchwarzWerk-Hotfix.zip und SchwarzWerk-Hotfix.zip.sha256. Ohne Änderungen wird nichts erzeugt.
Schlägt fehl, wenn sich Abhängigkeiten geändert haben: dann ist eine vollständige Version nötig.
"""
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_FILE = "tools/hotfix_base.txt"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    base_version = (ROOT / BASE_FILE).read_text(encoding="utf-8").strip()
    base_commit = git("log", "-1", "--format=%H", "--", BASE_FILE)
    if not base_commit:
        sys.exit("tools/hotfix_base.txt fehlt in der Historie.")
    deps = git("diff", "--name-only", base_commit, "HEAD", "--", "requirements.txt", "build_windows.ps1")
    if deps:
        sys.exit("Abhängigkeiten haben sich geändert – dafür ist eine vollständige Version nötig:\n" + deps)
    start = git("diff", "--name-only", base_commit, "HEAD", "--", "run.py", "overlay_loader.py")
    if start:  # Startdateien stecken in der EXE: wirken erst mit der nächsten vollständigen Version
        print("Hinweis: Änderungen an Startdateien sind nicht im Hotfix enthalten:\n" + start)
    changed = [p for p in git("diff", "--name-only", base_commit, "HEAD", "--", "schwarzwerk").splitlines()
               if p.endswith(".py") and "__pycache__" not in p and (ROOT / p).is_file()]
    if not changed:
        print("Keine Änderungen seit der Basis – kein Hotfix nötig.")
        return 0
    # vollständiger Satz aller Moduldateien (siehe Kopfkommentar)
    changed = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "schwarzwerk").glob("*.py"))
    init = (ROOT / "schwarzwerk" / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r'__version__ = "([^"]+)"', init).group(1)
    files = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in changed}
    manifest = {"version": version, "base": base_version, "files": files}
    out = ROOT / "SchwarzWerk-Hotfix.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("hotfix.json", json.dumps(manifest, indent=1))
        for p in changed:
            z.write(ROOT / p, p)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (ROOT / "SchwarzWerk-Hotfix.zip.sha256").write_text(f"{digest}  SchwarzWerk-Hotfix.zip\n", encoding="ascii")
    print(f"Hotfix {version} (für {base_version}): {len(changed)} Datei(en), {out.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
