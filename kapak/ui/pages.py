"""Ekranlar: Canlı, Geçmiş, İstatistik, Test, Ayar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLineEdit, QPushButton, QScrollArea, QSlider, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..calibration import Limits
from ..decision import FINAL, State
from .theme import STATE_COLOR, TEXT
from .widgets import Bars, Meter, ResultCard, Stat, Thumb, VideoView, YieldLine, card, label, num

FAULTY = (State.YARIM.value, State.ACIK.value)


def page(margins=(20, 18, 20, 18)) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    w.setObjectName("page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(14)
    return w, lay


def button(text: str, slot, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary" if primary else "")
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.clicked.connect(lambda: slot())
    return b


def table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().setDefaultSectionSize(40)
    return t


def cell(text, color: str = "", center: bool = False) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text))
    if color:
        it.setForeground(QColor(color))
    if center:
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return it


class LivePage:
    def __init__(self, open_wizard, reset) -> None:
        self.widget, lay = page()
        self.banner = label("", "banner", wrap=True)
        self.banner.hide()
        self.view = VideoView()
        self.result = ResultCard()
        self.meters = {"lift": Meter("Yükselme", " px"), "gap": Meter("Boşluk", " px"), "tilt": Meter("Eğiklik", "°")}
        self.total = Stat("Toplam")
        self.good = Stat("Sağlam", STATE_COLOR[State.KAPALI])
        self.bad = Stat("Hatalı", STATE_COLOR[State.ACIK])
        self.rate = Stat("Verim")
        stats = QWidget()
        grid = QGridLayout(stats)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, s in enumerate((self.total, self.good, self.bad, self.rate)):
            grid.addWidget(s, 0, i)
        side_w = QWidget()
        side_w.setFixedWidth(370)
        side = QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(14)
        side.addWidget(self.result)
        side.addWidget(card(*self.meters.values(), spacing=6))
        side.addWidget(card(stats))
        side.addStretch()
        row = QHBoxLayout()
        row.addWidget(button("Öğret (K)", open_wizard))
        row.addWidget(button("Sıfırla (R)", reset))
        side.addLayout(row)
        top = QHBoxLayout()
        top.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.banner)
        left.addWidget(self.view, 1)
        top.addLayout(left, 1)
        top.addWidget(side_w)
        self.thumbs = [Thumb() for _ in range(8)]
        strip = QHBoxLayout()
        strip.setSpacing(10)
        for t in self.thumbs:
            strip.addWidget(t)
        lay.addLayout(top, 1)
        lay.addLayout(strip)

    def set_banner(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.setVisible(bool(text))

    def set_meters(self, m, limits: Limits | None) -> None:
        for name, meter in self.meters.items():
            show = m is not None and limits is not None
            meter.set_value(getattr(m, name) if show else None, getattr(limits, name) if show else 1.0)

    def add_thumb(self, image, state: State, replace: bool) -> None:
        if not replace:
            for i in range(len(self.thumbs) - 1, 0, -1):
                self.thumbs[i].copy_from(self.thumbs[i - 1])
        self.thumbs[0].set(image, state)

    def set_counts(self, counts: dict[str, int]) -> None:
        good = counts.get(State.KAPALI.value, 0)
        bad = sum(counts.get(s, 0) for s in FAULTY)
        total = good + bad
        self.total.set(total)
        self.good.set(good)
        self.bad.set(bad)
        self.rate.set(f"%{100 * good / total:.0f}" if total else "—")


class HistoryPage:
    def __init__(self, storage) -> None:
        self.storage = storage
        self.widget, lay = page()
        self.filter = QComboBox()
        self.filter.addItems(["Hepsi"] + [s.value for s in FINAL])
        self.filter.currentIndexChanged.connect(lambda: self.refresh())
        head = QHBoxLayout()
        head.addWidget(label("Geçmiş", "title"))
        head.addStretch()
        head.addWidget(self.filter)
        head.addWidget(button("CSV'ye aktar", self._export))
        self.table = table(["No", "Zaman", "Sonuç", "Yükselme", "Boşluk", "Eğiklik", "Karar süresi"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._show)
        self.photo = label("Listeden bir şişe seçin.", "muted", wrap=True)
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo_card = card(self.photo)
        photo_card.setFixedWidth(380)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.table, 1)
        body.addWidget(photo_card)
        self.note = label("", "muted")
        lay.addLayout(head)
        lay.addLayout(body, 1)
        lay.addWidget(self.note)
        self.rows = []

    def refresh(self) -> None:
        state = None if self.filter.currentIndex() == 0 else self.filter.currentText()
        self.rows = self.storage.checks(state=state)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            values = [r["no"], r["zaman"], r["sonuc"], num(r["yukselme"]) + " px", num(r["bosluk"]) + " px",
                      num(r["egiklik"]) + "°", f"{r['karar_ms']:.0f} ms"]
            for j, v in enumerate(values):
                self.table.setItem(i, j, cell(v, STATE_COLOR[State(r["sonuc"])] if j == 2 else ""))
        self.note.setText(f"{len(self.rows)} kayıt" if self.rows else "Henüz kayıt yok.")

    def _show(self) -> None:
        i = self.table.currentRow()
        if not 0 <= i < len(self.rows):
            return
        pix = QPixmap(str(self.storage.photos / self.rows[i]["foto"]))
        if pix.isNull():
            self.photo.setText("Fotoğraf dosyası bulunamadı.")
        else:
            self.photo.setPixmap(pix.scaled(340, 480, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))

    def _export(self) -> None:
        export(self.widget, self.storage, "kontroller", self.note)


def export(parent, storage, name: str, note) -> None:
    path, _ = QFileDialog.getSaveFileName(parent, "CSV kaydet", str(Path.home() / "Desktop" / f"{name}.csv"), "CSV (*.csv)")
    if not path:
        return
    storage.flush()
    try:
        note.setText(f"{storage.export_csv(name, Path(path))} satır kaydedildi: {path}")
    except OSError as exc:
        note.setText(f"Dosya yazılamadı (Excel'de açık olabilir): {exc}")


class StatsPage:
    def __init__(self, storage) -> None:
        self.storage = storage
        self.widget, lay = page()
        lay.addWidget(label("İstatistik", "title"))
        self.total, self.rate = Stat("Toplam şişe"), Stat("Verim (sağlam oranı)")
        self.time = Stat("Ortalama karar süresi")
        lay.addWidget(card(self.total, self.rate, self.time, horizontal=True))
        self.bars, self.line = Bars(), YieldLine()
        row = QHBoxLayout()
        row.setSpacing(16)
        for title, chart in (("Sonuçların dağılımı", self.bars), ("Verimin değişimi", self.line)):
            box = card(label(title, "h2"), chart)
            box.layout().setStretch(1, 1)
            row.addWidget(box, 1)
        lay.addLayout(row, 1)
        lay.addWidget(label("Son 300 şişeye göre hesaplanır.", "muted"))

    def refresh(self) -> None:
        rows = self.storage.checks()[::-1]
        counts = {s: sum(r["sonuc"] == s.value for r in rows) for s in FINAL}
        self.bars.set([(s.value, n, STATE_COLOR[s]) for s, n in counts.items()])
        self.total.set(len(rows))
        self.rate.set(f"%{100 * counts[State.KAPALI] / len(rows):.0f}" if rows else "—")
        times = [r["karar_ms"] for r in rows if r["karar_ms"] > 0]
        self.time.set(f"{sum(times) / len(times):.0f} ms" if times else "—")
        good, values = 0, []
        for i, r in enumerate(rows, 1):
            good += r["sonuc"] == State.KAPALI.value
            values.append(100 * good / i)
        self.line.set(values)


class TestPage:
    """Doğru cevabı kullanıcı verir, program kendi cevabını yanına yazar."""

    COLUMNS = [State.KAPALI, State.YARIM, State.ACIK, State.BELIRSIZ]

    def __init__(self, storage, record) -> None:
        self.storage = storage
        self.widget, lay = page()
        self.name = QLineEdit("Test 1")
        self.name.setMaximumWidth(220)
        self.name.editingFinished.connect(self.refresh)
        head = QHBoxLayout()
        head.addWidget(label("Doğruluk testi", "title"))
        head.addStretch()
        head.addWidget(label("Test adı", "muted"))
        head.addWidget(self.name)
        head.addWidget(button("CSV'ye aktar", lambda: export(self.widget, storage, "testler", self.note)))
        lay.addLayout(head)
        lay.addWidget(label("Şişeyi koyun, sonra gerçek durumunu seçin (1, 2, 3). Öğretmede kullanmadığınız şişelerle yapın.", "muted", wrap=True))
        self.view, self.result = VideoView(), ResultCard()
        self.view.setMinimumSize(320, 180)
        left = QVBoxLayout()
        left.addWidget(self.view, 1)
        left.addWidget(self.result)
        right = QVBoxLayout()
        right.setSpacing(14)
        buttons = QHBoxLayout()
        for key, s in enumerate(FINAL, 1):
            b = button(f"{key}  Gerçekte {s.value}", lambda s=s: record(s))
            b.setStyleSheet(f"border: 2px solid {STATE_COLOR[s]}; padding: 14px 8px; font-weight: 600;")
            buttons.addWidget(b)
        right.addLayout(buttons)
        self.table = table(["Gerçek \\ Program"] + [s.value for s in self.COLUMNS])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFixedHeight(172)
        right.addWidget(self.table)
        self.acc, self.miss, self.count = Stat("Doğruluk (hedef %95)"), Stat("Hatalıya KAPALI dedi"), Stat("Deneme")
        right.addWidget(card(self.count, self.acc, self.miss, horizontal=True))
        self.note = label("", "muted", wrap=True)
        right.addWidget(self.note)
        right.addStretch()
        right.addWidget(button("Son denemeyi sil", self._delete))
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addLayout(left, 1)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)

    def test_name(self) -> str:
        return self.name.text().strip() or "Test 1"

    def _delete(self) -> None:
        self.storage.delete_last_test(self.test_name())
        self.storage.flush()
        self.note.setText("Son deneme silindi.")
        self.refresh()

    def refresh(self) -> None:
        rows = self.storage.tests(self.test_name())
        self.table.setRowCount(len(FINAL))
        for i, truth in enumerate(FINAL):
            self.table.setItem(i, 0, cell(truth.value, STATE_COLOR[truth]))
            for j, guess in enumerate(self.COLUMNS, 1):
                n = sum(r["dogru"] == truth.value and r["program"] == guess.value for r in rows)
                color = "" if not n else STATE_COLOR[State.KAPALI] if truth is guess else STATE_COLOR[State.ACIK]
                self.table.setItem(i, j, cell(n, color or TEXT, center=True))
        right = sum(r["dogru"] == r["program"] for r in rows)
        faulty = [r for r in rows if r["dogru"] in FAULTY]
        missed = sum(r["program"] == State.KAPALI.value for r in faulty)
        self.count.set(len(rows))
        self.acc.set(f"%{100 * right / len(rows):.1f}".replace(".", ",") if rows else "—")
        self.miss.set(f"{missed} / {len(faulty)}" if faulty else "—")


class SettingsPage(QWidget):
    camera_chosen = Signal(str)
    exposure_changed = Signal(object)

    def __init__(self, open_wizard, refresh_cameras) -> None:
        super().__init__()
        self.widget, outer = page()
        inner = QWidget()
        inner.setMaximumWidth(760)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.cameras = QComboBox()
        self.cameras.activated.connect(lambda i: self.camera_chosen.emit(self.cameras.itemData(i) or ""))
        row = QHBoxLayout()
        row.addWidget(self.cameras, 1)
        row.addWidget(button("Yenile", refresh_cameras))
        cam = card(label("Kamera", "h2"),
                   label("C270'i seçin.", "muted", wrap=True))
        cam.layout().addLayout(row)
        self.auto = QCheckBox("Otomatik pozlama (yavaşlatabilir)")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(-9, -3)
        self.slider_text = label("", "muted")
        self.auto.toggled.connect(self._exposure)
        self.slider.valueChanged.connect(self._exposure)
        expo = card(label("Pozlama", "h2"),
                    label("Değiştirirseniz yeniden öğretin (K).", "muted", wrap=True), self.auto, self.slider, self.slider_text)
        self.cal_text = label("", "muted", wrap=True)
        cal = card(label("Şişeyi öğret", "h2"), self.cal_text, button("Öğret (K)", open_wizard, primary=True))
        self.sound = QCheckBox("Hatalı şişede sesli uyar")
        other = card(label("Ses", "h2"), self.sound)
        lay.addWidget(label("Ayar", "title"))
        for c in (cam, expo, cal, other):
            lay.addWidget(c)
        lay.addWidget(label("Kısayollar: Space fotoğraf kaydet · F11 tam ekran · K öğret · R sayaçları sıfırla", "muted"))
        lay.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        area.viewport().setObjectName("viewport")
        inner.setObjectName("page")
        outer.addWidget(area)

    def set_exposure(self, value: int | None) -> None:
        for w in (self.auto, self.slider):
            w.blockSignals(True)
        self.auto.setChecked(value is None)
        self.slider.setValue(-6 if value is None else value)
        for w in (self.auto, self.slider):
            w.blockSignals(False)
        self._labels()

    def _labels(self) -> None:
        self.slider.setEnabled(not self.auto.isChecked())
        ms = 1000 * 2.0 ** self.slider.value()
        self.slider_text.setText("Kamera kendisi ayarlıyor" if self.auto.isChecked()
                                 else f"Değer {self.slider.value()} (yaklaşık {num(ms)} ms)")

    def _exposure(self, *_args) -> None:
        self._labels()
        self.exposure_changed.emit(None if self.auto.isChecked() else self.slider.value())

    def set_cameras(self, cams, selected: str) -> None:
        self.cameras.clear()
        self.cameras.addItem("Kamera seçin", "")
        for c in cams:
            self.cameras.addItem(c.name, c.name)
        if selected and self.cameras.findData(selected) < 0:
            self.cameras.addItem(f"{selected} (bağlı değil)", selected)
        self.cameras.setCurrentIndex(max(0, self.cameras.findData(selected)))
