"""Prüft mit den echten Schriften des Systems, ob die Arbeitsansicht in 1280 Pixel passt (1920 Pixel bei 150 %).

Die Oberflächen-Tests laufen unter Windows ohne Bildschirm und dort ohne Schriften; ihre Breiten sagen nichts aus.
Aufruf:  python tools/check_width.py
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LOCALAPPDATA"] = os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()

from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from schwarzwerk.app import MainWindow  # noqa: E402

LIMIT = 1280
app = QApplication([])
win = MainWindow()
win.file_label.setText("Ein wirklich sehr langer Dateiname " * 6 + ".pdf")
win.nav_label.setText("345 Stellen")
win.pages.setCurrentWidget(win.workspace)
win.show()
app.processEvents()
width = win.minimumSizeHint().width()
fm = win.save_btn.fontMetrics()
real = fm.horizontalAdvance("iiii") < fm.horizontalAdvance("WWWW")   # ohne Schriften sind alle Zeichen gleich breit
print(f"Schrift: {QFontInfo(win.save_btn.font()).family()}, echte Schrift: {real}, "
      f"Plattform: {app.platformName()}, Mindestbreite: {width} (erlaubt {LIMIT})")
sys.stdout.flush()
os._exit(0 if real and width <= LIMIT else 1)
