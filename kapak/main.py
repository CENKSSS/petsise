"""Çalıştırma:  python -m kapak.main            (gerçek kamera)
              python -m kapak.main --demo     (simülasyon, kamera gerekmez)"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .ui.window import MainWindow

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    demo = "--demo" in sys.argv
    # Görev çubuğunda Python değil, programın kendi simgesi görünsün.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PillCheck.KapakKontrol")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ROOT / "kapak" / "simge.ico")))
    app.setApplicationName("KapakKontrol")
    # Simülasyon kayıtları gerçek sonuçlara karışmasın diye ayrı klasöre yazılır.
    window = MainWindow(ROOT / ("data-simulasyon" if demo else "data"), demo)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
