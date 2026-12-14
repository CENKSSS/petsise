"""Ana pencere: parçaları birbirine bağlar."""
from __future__ import annotations

import json
import time
import winsound
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..analyzer import Analyzer
from ..calibration import Calibration
from ..camera import CameraInfo, CameraSource, DemoSource, LatestFrame, list_cameras
from ..decision import FINAL, Decision, State
from ..storage import Storage
from ..worker import Result, Worker
from .pages import HistoryPage, LivePage, SettingsPage, StatsPage, TestPage
from .theme import MUTED, QSS, STATE_COLOR
from .widgets import label, num
from .wizard import Wizard


class MainWindow(QMainWindow):
    def __init__(self, folder: Path, demo: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("KapakKontrol")
        self.setStyleSheet(QSS)
        self.resize(1440, 860)
        self.setMinimumSize(1100, 700)
        self.folder, self.demo = folder, demo
        self.options = self._load_options()
        self.storage = Storage(folder)
        self.session = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.counts: dict[str, int] = {}
        self._active_state: State | None = None
        self.wizard: Wizard | None = None
        self.last: Result | None = None
        self.calibration: Calibration | None = None
        self._delays: list[float] = []
        self._offered_wizard = False

        self.box = LatestFrame()
        self.worker = Worker(self.box)
        self.worker.ready.connect(self._on_ready)
        self.worker.event.connect(self._on_event)
        self.camera = None

        self.live = LivePage(self.open_wizard, self.reset)
        self.history = HistoryPage(self.storage)
        self.stats = StatsPage(self.storage)
        self.test = TestPage(self.storage, self.record_test)
        self.settings = SettingsPage(self.open_wizard, self.refresh_cameras)
        self._build()
        self._shortcuts()

        self.settings.camera_chosen.connect(self._choose_camera)
        self.settings.exposure_changed.connect(self._set_exposure)
        self.settings.set_exposure(self.options["pozlama"])
        self.settings.sound.setChecked(self.options["ses"])
        self.settings.sound.toggled.connect(lambda on: self._option("ses", on))
        if demo:
            self.live.view.badge = self.test.view.badge = "SİMÜLASYON (gerçek kamera değil)"
        self.refresh_cameras(first=True)
        self._load_calibration()
        self.live.set_counts({})
        self.test.refresh()
        self.worker.start()
        self._start_camera()

        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.centralWidget().setFocus()

    # ---- kurulum
    def _build(self) -> None:
        bar = QFrame()
        bar.setObjectName("bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 8, 20, 8)
        row.setSpacing(4)
        row.addWidget(label("KapakKontrol", "brand"))
        row.addSpacing(24)
        self.stack = QStackedWidget()
        group = QButtonGroup(self)
        pages = [("Canlı", self.live), ("Geçmiş", self.history), ("İstatistik", self.stats),
                 ("Test", self.test), ("Ayar", self.settings)]
        self.nav = []
        for i, (name, pg) in enumerate(pages):
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            group.addButton(b)
            row.addWidget(b)
            self.nav.append(b)
            self.stack.addWidget(pg.widget)
        row.addStretch()
        self.status = label("", "muted")
        row.addWidget(self.status)
        root = QWidget()
        root.setObjectName("root")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.go(0)

    def _shortcuts(self) -> None:
        for key, slot in {"F11": self.toggle_full, "K": self.open_wizard, "R": self.reset, "Space": self.save_photo,
                          "1": lambda: self._test_key(0), "2": lambda: self._test_key(1),
                          "3": lambda: self._test_key(2)}.items():
            QShortcut(QKeySequence(key), self, activated=slot)

    def go(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav[index].setChecked(True)
        if index in (1, 2, 3):
            self.storage.flush()
            (self.history, self.stats, self.test)[index - 1].refresh()

    def toggle_full(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ---- seçenekler ve kamera
    def _load_options(self) -> dict:
        # -4: loş odada bile 30 kare/sn; otomatik pozlama C270'i 15'e düşürüyor.
        options = {"kamera": "", "pozlama": -4, "ses": False}
        path = self.folder / "secenekler.json"
        if path.exists():
            try:
                options.update(json.loads(path.read_text(encoding="utf-8")))
            except ValueError:
                pass  # bozuk dosya: varsayılanlarla devam
        return options

    def _option(self, name: str, value) -> None:
        self.options[name] = value
        if not self.demo:
            (self.folder / "secenekler.json").write_text(json.dumps(self.options, ensure_ascii=False), encoding="utf-8")

    def refresh_cameras(self, first: bool = False) -> None:
        if self.demo:
            self.settings.set_cameras([CameraInfo(0, 0, "SİMÜLASYON", False)], "SİMÜLASYON")
            return
        cams = list_cameras()
        c270 = next((c.name for c in cams if c.is_c270), "")
        if first and not self.options["kamera"] and c270:
            self.options["kamera"] = c270
        elif not first and c270 and not self.options["kamera"]:
            self._choose_camera(c270)
        self.settings.set_cameras(cams, self.options["kamera"])

    def _choose_camera(self, name: str) -> None:
        self._option("kamera", name)
        self._start_camera()

    def _start_camera(self) -> None:
        if self.camera:
            self.camera.stop()
            self.camera.join(timeout=3)
            self.camera = None
        if self.demo:
            self.camera = DemoSource(self.box)
        elif self.options["kamera"]:
            self.camera = CameraSource(self.options["kamera"], self.box, exposure=self.options["pozlama"])
        if self.camera:
            self.camera.start()

    def _set_exposure(self, value: int | None) -> None:
        self._option("pozlama", value)
        if self.camera:
            self.camera.set_exposure(value)

    # ---- ayar
    def _load_calibration(self) -> None:
        if self.demo:
            from ..scene import CAP_ROI, NECK_ROI, render
            cal = Calibration(CAP_ROI, NECK_ROI, render("bos"), render("kapali"), complete=True)
        else:
            cal = Calibration.load(self.folder / "ayar")
        self._use_calibration(cal)

    def _use_calibration(self, cal: Calibration | None) -> None:
        self.calibration = cal
        self.worker.set_analyzer(Analyzer(cal) if cal else None)
        if cal:
            lim = cal.limits
            self.settings.cal_text.setText(
                f"Öğretildi. Sınırlar: yükselme {num(lim.lift)} px, boşluk {num(lim.gap)} px, "
                f"eğiklik {num(lim.tilt)}°. Kamera, ışık veya şişe değişirse yeniden öğretin.")
        else:
            self.settings.cal_text.setText("Henüz öğretilmedi.")

    def open_wizard(self) -> None:
        if self.wizard:
            return
        if not self.camera or not self.camera.connected:
            QMessageBox.information(self, "Kamera gerekli", "Önce kamerayı takın, Ayar ekranından seçin.")
            return
        self.wizard = Wizard(self, self.worker, self.camera)
        self.wizard.setModal(True)
        self.wizard.finished.connect(self._wizard_done)
        self.wizard.show()

    def _wizard_done(self, code: int) -> None:
        wizard, self.wizard = self.wizard, None
        if code and wizard.calibration:
            cal = wizard.calibration
            if not self.demo:
                try:
                    cal.save(self.folder / "ayar")
                except OSError as exc:
                    QMessageBox.warning(self, "Kaydedilemedi", f"Ayar bu oturumda kullanılacak ama kaydedilemedi: {exc}")
            self._use_calibration(cal)
        else:
            self._use_calibration(self.calibration)
        self._active_state = None
        wizard.deleteLater()

    # ---- canlı akış
    def _crop(self, image: np.ndarray) -> np.ndarray:
        """Kaydedilen fotoğraf: yalnızca kapak ve boyun bölgesi."""
        if self.calibration is None:
            return image
        x, y, w, h = self.calibration.region()
        return image[y:y + h, x:x + w]

    def _on_ready(self) -> None:
        r = self.worker.take()
        if r is None:
            return
        self.last = r
        if self.wizard:
            self.wizard.on_result(r)
            return
        target = {0: self.live, 3: self.test}.get(self.stack.currentIndex())
        if target is None:
            return
        boxes = []
        if r.decision:
            color = STATE_COLOR[r.decision.state]
            if r.measurement.cap_box and r.decision.state in (State.KAPALI, State.YARIM, State.BELIRSIZ):
                boxes.append((r.measurement.cap_box, color, r.decision.state.value))
            elif r.decision.state is State.ACIK:
                boxes.append((self.calibration.cap_roi, color, r.decision.state.value))
            target.result.set_decision(r.decision)
        target.view.show_image(r.image, boxes)
        if target is self.live:
            capped = r.decision and r.decision.state in (State.KAPALI, State.YARIM, State.BELIRSIZ)
            self.live.set_meters(r.measurement if capped and r.measurement.cap_box else None,
                                 self.calibration.limits if self.calibration else None)
        self._delays.append((time.perf_counter() - r.time) * 1000)

    def _on_event(self, r: Result) -> None:
        if self.wizard or not self.calibration:
            return
        kind, seconds = r.event
        state, crop = r.decision.state, self._crop(r.image).copy()
        fresh = kind == "yeni" or self._active_state is None
        if fresh:
            self.storage.add_check(self.session, state, r.decision.margin, r.measurement, seconds * 1000, crop)
        else:
            self.storage.update_check(state, r.decision.margin, r.measurement, seconds * 1000, crop)
            self.counts[self._active_state.value] -= 1
        self.counts[state.value] = self.counts.get(state.value, 0) + 1
        self._active_state = state
        self.live.add_thumb(crop, state, replace=not fresh)
        self.live.set_counts(self.counts)
        if self.options["ses"] and state is not State.KAPALI:
            winsound.MessageBeep(winsound.MB_ICONHAND)

    def _tick(self) -> None:
        connected = bool(self.camera and self.camera.connected)
        message = self.camera.message if self.camera else "Kamera seçilmedi. Ayar ekranından seçin."
        stale = self.last is None or time.perf_counter() - self.last.time > 1.0
        if self._delays:
            delay = sum(self._delays) / len(self._delays)
            self._delays.clear()
            self.status.setText(f"● {self.camera.camera_name if self.camera else ''}   {self.last.fps:.0f} kare/sn   "
                                f"program gecikmesi {delay:.0f} ms")
            self.status.setToolTip("Karenin programa ulaşmasından çizilmesine kadar geçen süre. "
                                   "Kameranın kendi gecikmesi (yaklaşık 35–70 ms) buna dahil değildir.")
        banner = ""
        if not connected or stale:
            for pg in (self.live, self.test):
                pg.view.message = message
                pg.view.show_image(None)
                pg.result.set_decision(Decision(State.BEKLENIYOR, reason="Kamera görüntüsü yok"))
            self.live.set_meters(None, None)
            self.status.setText(f"○ {message}")
            banner = message
        elif self.calibration is None:
            banner = "Önce şişeyi öğretin: K'ya basın."
            self.live.result.set_decision(Decision(State.BEKLENIYOR, reason="K'ya basıp şişeyi öğretin"))
            if not self._offered_wizard:  # ilk açılışta sihirbaz kendiliğinden gelir
                self._offered_wizard = True
                self.open_wizard()
        elif self.last.image.shape[1::-1] != self.calibration.size:
            banner = "Kamera ayarı değişmiş, yeniden öğretin (K)."
            self.live.result.set_decision(Decision(State.BELIRSIZ, reason="Çözünürlük değişmiş"))
        elif self.calibration.camera and self.camera.camera_name != self.calibration.camera:
            banner = "Kamera değişmiş, yeniden öğretin (K)."
        elif self.storage.error:
            banner = self.storage.error
        elif 0 < self.last.fps < 20:
            banner = f"Kamera yavaş ({self.last.fps:.0f} kare/sn). Işığı artırın."
        self.live.set_banner(banner)

    # ---- düğmeler
    def save_photo(self) -> None:
        if self.last:
            self.storage.save_photo(self._crop(self.last.image).copy())
            self.statusBar().showMessage("Fotoğraf kaydedildi: data/fotograflar", 3000)

    def reset(self) -> None:
        ask = QMessageBox(QMessageBox.Icon.Question, "Sayaçları sıfırla",
                          "Ekrandaki sayaçlar sıfırlansın mı? Geçmişteki kayıtlar silinmez.", parent=self)
        yes = ask.addButton("Sıfırla", QMessageBox.ButtonRole.AcceptRole)
        ask.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole)
        ask.exec()
        if ask.clickedButton() is yes:
            self.counts.clear()
            self._active_state = None
            self.live.set_counts({})
            for t in self.live.thumbs:
                t.clear()

    def _test_key(self, i: int) -> None:
        if self.stack.currentIndex() == 3 and not self.test.name.hasFocus():
            self.record_test(FINAL[i])

    def record_test(self, truth: State) -> None:
        r = self.last
        if r is None or r.decision is None or time.perf_counter() - r.time > 1.0:
            self.test.note.setText("Kamera görüntüsü ya da ayar yok, deneme kaydedilmedi.")
            return
        if r.decision.state not in (*FINAL, State.BELIRSIZ):
            self.test.note.setText("Şişe tutucuda ve hareketsiz olmalı, deneme kaydedilmedi.")
            return
        self.storage.add_test(self.test.test_name(), truth, r.decision.state, r.measurement, self._crop(r.image).copy())
        self.storage.flush()
        ok = "doğru" if truth is r.decision.state else "YANLIŞ"
        self.test.note.setText(f"Kaydedildi: gerçek {truth.value}, program {r.decision.state.value} ({ok}).")
        self.test.refresh()

    def closeEvent(self, event) -> None:
        self.timer.stop()
        if self.camera:
            self.camera.stop()
            self.camera.join(timeout=3)
        self.worker.stop()
        self.storage.close()
        super().closeEvent(event)
