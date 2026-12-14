"""Ayar sihirbazı: boş tutucu, kapalı şişe, kutular, örnekler, sınır hesabı."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..analyzer import Analyzer, Measurement
from ..calibration import Calibration, fit_limits
from ..decision import MOTION_LIMIT, NECK_MIN
from ..worker import Result
from .theme import ACCENT, STATE_COLOR
from .widgets import State, VideoView, card, label, num

SAMPLES = 10       # her durumdan istenen örnek
MIN_SAMPLES = 5    # en az bu kadarla geçilebilir
AVERAGE = 7        # bir örnek kaç karenin ortancası

STEPS = [
    ("Boş yer", "Şişeyi oradan alın, yer boş kalsın.\n“Çek”e basın."),
    ("Kapalı şişe", "Kapalı şişeyi koyun.\n“Çek”e basın."),
    ("Kapağı işaretle", "Kapağın çevresine fareyle kutu çizin.\n“İleri”ye basın."),
    ("Boynu işaretle", "Kapağın altındaki boyna kutu çizin.\n“İleri”ye basın."),
    ("Kapalı örnekler", "Kapalı şişeyi koyun, “Örnek al”a basın.\nŞişeyi elinize alın, aynı yere geri koyun, yine basın.\n10 kez tekrarlayın."),
    ("Yarım örnekler", "Kapağı gevşetin veya eğin.\nŞişeyi koyun, “Örnek al”a basın.\n10 kez tekrarlayın."),
    ("Açık örnekler", "Kapağı çıkarın.\nŞişeyi koyun, “Örnek al”a basın.\n10 kez tekrarlayın."),
    ("Bitti", ""),
]


def sharpness(image: np.ndarray) -> float:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    return float(cv2.Laplacian(gray[h // 4:3 * h // 4, w // 4:3 * w // 4], cv2.CV_64F).var())


class Wizard(QDialog):
    def __init__(self, parent, worker, camera) -> None:
        super().__init__(parent)
        self.setWindowTitle("Şişeyi öğret")
        self.resize(1120, 700)
        self.worker, self.camera = worker, camera
        self.step = 0
        self.empty = self.closed = None
        self.cap_roi = self.neck_roi = None
        self.calibration: Calibration | None = None
        self.samples: dict[int, list[Measurement]] = {4: [], 5: [], 6: []}
        self._collect: list[Measurement] | None = None
        self._result: Result | None = None
        worker.set_analyzer(None)

        self.view = VideoView()
        self.view.box_drawn.connect(self._box)
        self.counter = label("", "muted")
        self.title = label("", "title")
        self.text = label("", wrap=True)
        self.info = label("", "muted", wrap=True)
        self.warn = label("", "banner", wrap=True)
        self.main = QPushButton()
        self.main.setObjectName("primary")
        self.main.clicked.connect(self._main)
        self.undo = QPushButton("Son örneği sil")
        self.undo.clicked.connect(self._undo)
        self.back = QPushButton("Geri")
        self.back.clicked.connect(lambda: self._go(self.step - 1))
        self.next = QPushButton("İleri")
        self.next.clicked.connect(lambda: self._go(self.step + 1))

        side = card(self.counter, self.title, self.text, self.info, self.warn)
        side.setFixedWidth(350)
        lay = side.layout()
        lay.addStretch()
        lay.addWidget(self.main)
        lay.addWidget(self.undo)
        row = QHBoxLayout()
        row.addWidget(self.back)
        row.addWidget(self.next)
        lay.addLayout(row)
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)
        root.addWidget(self.view, 1)
        root.addWidget(side)
        self._go(0)

    # ---- adımlar
    def _go(self, step: int) -> None:
        if step == 4 and self.step == 3 and not self._start_measuring():
            return
        if step == 7:
            self._finish_fit()
        self.step = step
        self._collect = None
        self._say("")
        self.info.setText("")
        name, text = STEPS[step]
        self.counter.setText(f"Adım {step + 1} / {len(STEPS)}")
        self.title.setText(name)
        self.text.setText(text if step != 7 else self._summary)
        self.view.drawing = step in (2, 3)
        self.view.setCursor(Qt.CursorShape.CrossCursor if self.view.drawing else Qt.CursorShape.ArrowCursor)
        self._refresh()

    def _say(self, text: str) -> None:
        self.warn.setText(text)
        self.warn.setVisible(bool(text))

    def _refresh(self) -> None:
        s = self.step
        self.undo.setVisible(s in self.samples and bool(self.samples[s]))
        self.main.setVisible(s not in (2, 3))
        self.main.setText("Çek" if s < 2 else "Örnek al (Space)" if s in self.samples else "Kaydet ve başla")
        ready = {0: self.empty is not None, 1: self.closed is not None, 2: self.cap_roi is not None,
                 3: self.neck_roi is not None}.get(s, len(self.samples.get(s, [])) >= MIN_SAMPLES)
        self.next.setVisible(s != 7)
        self.next.setEnabled(ready)
        self.back.setEnabled(s > 0)
        if s in self.samples:
            n = len(self.samples[s])
            self.info.setText(f"{n} / {SAMPLES} örnek (en az {MIN_SAMPLES})")
        if s == 7:
            self.main.setEnabled(self.report.open_ok)
        elif s in self.samples:
            self.main.setEnabled(self._collect is None)
        else:
            self.main.setEnabled(True)
        frozen = self.closed if s in (2, 3) else None
        if frozen is not None:
            self._draw(frozen)

    def _start_measuring(self) -> bool:
        self.calibration = Calibration(self.cap_roi, self.neck_roi, self.empty, self.closed,
                                       camera=self.camera.camera_name, exposure=self.camera.exposure)
        try:
            analyzer = Analyzer(self.calibration)
        except ValueError as exc:
            self._say(str(exc))
            return False
        self.contrast = analyzer.contrast
        for s in self.samples.values():
            s.clear()
        self.worker.set_analyzer(analyzer)
        return True

    def _main(self) -> None:
        if self.step in (0, 1):
            if self._result is None or not self.camera.connected:
                self._say("Kameradan görüntü gelmiyor.")
                return
            image = self._result.image.copy()
            if self.step == 0:
                self.empty = image
            else:
                self.closed = image
                self.cap_roi = self.neck_roi = None
            self._go(self.step + 1)
        elif self.step in self.samples:
            self._collect = []
            self._say("")
            self._refresh()
        else:
            self.accept()

    def _undo(self) -> None:
        self.samples[self.step].pop()
        self._refresh()

    def _box(self, box: tuple) -> None:
        if self.step == 2:
            self.cap_roi = box
        elif self.step == 3:
            if self.cap_roi and box[1] < self.cap_roi[1] + self.cap_roi[3] // 2:
                self._say("Boyun kutusu kapağın altında olmalı.")
                return
            self.neck_roi = box
        self._say("")
        self._refresh()

    def _draw(self, image) -> None:
        boxes = []
        if self.cap_roi:
            boxes.append((self.cap_roi, STATE_COLOR[State.KAPALI], "kapak"))
        if self.neck_roi:
            boxes.append((self.neck_roi, ACCENT, "boyun"))
        self.view.show_image(image, boxes)

    # ---- canlı sonuç
    def on_result(self, r: Result) -> None:
        self._result = r
        if self.step in (2, 3):
            return  # kutu çizerken görüntü dondurulur
        if self.step >= 4:
            m = r.measurement
            box = [(m.cap_box, STATE_COLOR[State.BEKLENIYOR], "")] if m and m.cap_box else []
            self.view.show_image(r.image, box)
        else:
            self.view.show_image(r.image)
            self.info.setText(f"Netlik: {sharpness(r.image):.0f} (yüksek olsun)\n"
                              f"Hız: {r.fps:.0f} kare/sn" + ("\nHız düşük: ışığı artırın." if 0 < r.fps < 20 else ""))
        if self._collect is not None and r.measurement:
            self._add(r.measurement)

    def _add(self, m: Measurement) -> None:
        if m.motion > MOTION_LIMIT:
            self._collect.clear()
            return
        self._collect.append(m)
        if len(self._collect) < AVERAGE:
            return
        picked = self._collect
        self._collect = None
        mid = Measurement(0, picked[-1].brightness, neck_score=min(p.neck_score for p in picked))
        for f in ("presence", "cap_ratio", "lift", "gap", "tilt"):
            setattr(mid, f, float(np.median([getattr(p, f) for p in picked])))
        problem = ""
        if mid.neck_score < NECK_MIN:
            problem = "Şişe tanınmadı, yeniden koyun."
        elif self.step in (4, 5) and mid.cap_ratio < 0.4:
            problem = "Kapak görünmüyor, kapağı takın."
        elif self.step == 6 and mid.cap_ratio > 0.6:
            problem = "Kapak görünüyor, kapağı çıkarın."
        if problem:
            self._say(problem)
        else:
            self.samples[self.step].append(mid)
        self._refresh()

    def _finish_fit(self) -> None:
        self.report = rep = fit_limits(self.samples[4], self.samples[5], self.samples[6])
        self.calibration.limits = rep.limits
        self.calibration.complete = True
        lim = rep.limits
        text = (f"Yarım kapak: {rep.detected}/{rep.total} doğru.\n\n"
                f"Yükselme sınırı: {num(lim.lift)} piksel\nBoşluk sınırı: {num(lim.gap)} piksel\n"
                f"Eğiklik sınırı: {num(lim.tilt)}°")
        if not rep.open_ok:
            text += "\n\nAçık ile kapalı karışıyor. Arka plan rengini değiştirin."
        elif not rep.ok:
            text += ("\n\nYarım kapak iyi ayırt edilemiyor. Kamerayı yandan baktırın veya yaklaştırın.")
        self._summary = text

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Space and self.main.isVisible() and self.main.isEnabled():
            self._main()
        else:
            super().keyPressEvent(e)
