"""Erzeugt assets/SchwarzWerk.ico für den EXE-Build."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6.QtGui import QGuiApplication  # noqa: E402

app = QGuiApplication([])
from schwarzwerk.theme import app_icon_pixmap  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "SchwarzWerk.ico"
assert app_icon_pixmap(256).save(out, "ICO"), "ICO konnte nicht geschrieben werden"
print("Icon:", out)
