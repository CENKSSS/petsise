"""Elle çizilen arayüz parçaları."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..decision import Decision, State
from . import theme
from .theme import STATE_COLOR, font

BOLD, SEMI = QFont.Weight.Bold, QFont.Weight.DemiBold


def to_qimage(bgr: np.ndarray) -> QImage:
    bgr = np.ascontiguousarray(bgr)
    h, w = bgr.shape[:2]
    return QImage(bgr.data, w, h, 3 * w, QImage.Format.Format_BGR888).copy()


def num(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def card(*widgets, spacing: int = 12, horizontal: bool = False) -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    lay = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w)
    return frame


def draw_icon(p: QPainter, state: State, r: QRectF, color: QColor) -> None:
    """Renkten bağımsız okunabilsin diye her sonucun kendi simgesi var."""
    p.save()
    pen = QPen(color, max(2.0, r.width() * 0.13), Qt.PenStyle.SolidLine,
               Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def at(x, y):
        return QPointF(r.x() + x * r.width(), r.y() + y * r.height())
    if state is State.KAPALI:
        p.drawPolyline([at(.15, .55), at(.40, .80), at(.87, .22)])
    elif state is State.ACIK:
        p.drawLine(at(.2, .2), at(.8, .8))
        p.drawLine(at(.8, .2), at(.2, .8))
    elif state is State.YARIM:
        p.drawLine(at(.5, .12), at(.5, .58))
        p.drawPoint(at(.5, .86))
    elif state is State.BEKLENIYOR:
        for x in (.2, .5, .8):
            p.drawPoint(at(x, .5))
    elif state is State.BELIRSIZ:
        f = font(max(8, int(r.height() * 1.05)), BOLD)
        p.setFont(f)
        p.drawText(r.adjusted(-6, -6, 6, 6), Qt.AlignmentFlag.AlignCenter, "?")
    else:
        p.drawLine(at(.2, .5), at(.8, .5))
    p.restore()


class VideoView(QWidget):
    """Canlı görüntü. Ayar sırasında üstüne kutu da çizdirilebilir."""

    box_drawn = Signal(tuple)

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(420, 236)
        self._image: np.ndarray | None = None
        self.message = "Kamera bekleniyor"
        self.boxes: list[tuple[tuple, QColor, str]] = []
        self.badge = ""
        self.drawing = False
        self._drag: tuple[QPointF, QPointF] | None = None

    def sizeHint(self) -> QSize:
        return QSize(960, 540)

    def show_image(self, image: np.ndarray | None, boxes=()) -> None:
        self._image, self.boxes = image, list(boxes)
        self.update()

    def _target(self) -> QRectF:
        h, w = self._image.shape[:2] if self._image is not None else (9, 16)
        s = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._target()
        clip = QPainterPath()
        clip.addRoundedRect(t, 14, 14)
        p.setClipPath(clip)
        p.fillRect(t, QColor("#080B14"))
        if self._image is None:
            p.setPen(QColor(theme.MUTED))
            p.setFont(font(17))
            p.drawText(t.adjusted(24, 24, -24, -24),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
            return
        ratio = self.devicePixelRatioF()
        size = (max(1, round(t.width() * ratio)), max(1, round(t.height() * ratio)))
        small = cv2.resize(self._image, size, interpolation=cv2.INTER_AREA
                           if size[0] < self._image.shape[1] else cv2.INTER_LINEAR)
        p.drawImage(t, QImage(small.data, size[0], size[1], 3 * size[0], QImage.Format.Format_BGR888))
        s = t.width() / self._image.shape[1]
        for (x, y, w, h), color, text in self.boxes:
            r = QRectF(t.x() + x * s, t.y() + y * s, w * s, h * s)
            p.setPen(QPen(QColor(color), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 6, 6)
            if text:
                p.setFont(font(14, BOLD))
                tw = QFontMetrics(p.font()).horizontalAdvance(text) + 18
                tag = QRectF(r.x() - 1.5, max(t.y() + 4, r.y() - 30), tw, 24)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(color))
                p.drawRoundedRect(tag, 6, 6)
                p.setPen(QColor("#08101F"))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)
        if self.badge:
            p.setFont(font(13, BOLD))
            tw = QFontMetrics(p.font()).horizontalAdvance(self.badge) + 24
            tag = QRectF(t.x() + 14, t.y() + 14, tw, 28)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 176, 32, 235))
            p.drawRoundedRect(tag, 8, 8)
            p.setPen(QColor("#08101F"))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, self.badge)
        if self._drag:
            p.setPen(QPen(QColor(theme.ACCENT), 2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(76, 141, 255, 40))
            p.drawRect(QRectF(*self._drag).normalized())

    def mousePressEvent(self, e) -> None:
        if self.drawing and self._image is not None:
            self._drag = (e.position(), e.position())

    def mouseMoveEvent(self, e) -> None:
        if self._drag:
            self._drag = (self._drag[0], e.position())
            self.update()

    def mouseReleaseEvent(self, _e) -> None:
        if not self._drag:
            return
        t = self._target()
        r = QRectF(*self._drag).normalized().intersected(t)
        self._drag = None
        self.update()
        s = self._image.shape[1] / t.width()
        box = tuple(int(v) for v in ((r.x() - t.x()) * s, (r.y() - t.y()) * s, r.width() * s, r.height() * s))
        if box[2] >= 20 and box[3] >= 12:
            self.box_drawn.emit(box)


class ResultCard(QWidget):
    """Büyük sonuç. Renk 150 ms'de geçer; yazı anında değişir."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.decision = Decision(State.BEKLENIYOR, reason="Başlıyor")
        self._color = QColor(STATE_COLOR[State.BEKLENIYOR])
        self._anim = QVariantAnimation(self, duration=150)
        self._anim.valueChanged.connect(self._on_color)

    def _on_color(self, c: QColor) -> None:
        self._color = c
        self.update()

    def set_decision(self, d: Decision) -> None:
        if d.state is not self.decision.state:
            self._anim.stop()
            self._anim.setStartValue(self._color)
            self._anim.setEndValue(QColor(STATE_COLOR[d.state]))
            self._anim.start()
        self.decision = d
        self.setAccessibleName(f"{d.state.value}. {d.reason}")
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(self._color, 2))
        p.setBrush(theme.mix(theme.CARD, self._color, 0.20))
        p.drawRoundedRect(r, 16, 16)
        d = self.decision
        draw_icon(p, d.state, QRectF(24, 16, 34, 34), self._color)
        if d.margin:
            p.setFont(font(15, SEMI))
            p.setPen(self._color)
            p.drawText(QRectF(80, 14, r.width() - 102, 38),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"Güven %{d.margin * 100:.0f}")
        size = 56
        while size > 24 and QFontMetrics(font(size, BOLD)).horizontalAdvance(d.state.value) > r.width() - 48:
            size -= 2
        p.setFont(font(size, BOLD))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(24, 50, r.width() - 48, 70),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d.state.value)
        p.setFont(font(15))
        p.setPen(theme.mix(theme.TEXT, theme.MUTED, 0.35))
        p.drawText(QRectF(24, 122, r.width() - 48, 48),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, d.reason)


class Meter(QWidget):
    """Ölçüm çubuğu: ortadaki çizgi sınırdır, sağına geçen YARIM sayılır."""

    def __init__(self, title: str, unit: str) -> None:
        super().__init__()
        self.title, self.unit = title, unit
        self.value: float | None = None
        self.limit = 1.0
        self.setFixedHeight(46)
        self.setToolTip("Çizgi sınırdır. Çubuk çizgiyi geçerse kapak YARIM sayılır.")

    def set_value(self, value: float | None, limit: float) -> None:
        self.value, self.limit = value, limit
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        p.setFont(font(14))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 0, w, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)
        text = "—" if self.value is None else f"{abs(self.value):.1f}{self.unit} / {self.limit:.1f}{self.unit}".replace(".", ",")
        p.setPen(QColor(theme.TEXT))
        p.setFont(font(14, SEMI))
        p.drawText(QRectF(0, 0, w, 22), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.LINE))
        p.drawRoundedRect(QRectF(0, 30, w, 8), 4, 4)
        if self.value is not None:
            ratio = abs(self.value) / self.limit
            state = State.YARIM if ratio > 1.1 else State.BELIRSIZ if ratio > 0.9 else State.KAPALI
            p.setBrush(QColor(STATE_COLOR[state]))
            p.drawRoundedRect(QRectF(0, 30, max(8.0, min(1.0, ratio / 2) * w), 8), 4, 4)
        p.setBrush(QColor(theme.TEXT))
        p.drawRoundedRect(QRectF(w / 2 - 1, 26, 2, 16), 1, 1)


class Stat(QWidget):
    def __init__(self, title: str, color: str = theme.TEXT) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.value = QLabel("0")
        self.value.setFont(font(30, BOLD))
        self.value.setStyleSheet(f"font-size: 30px; font-weight: 700; color: {color};")
        lay.addWidget(self.value)
        lay.addWidget(label(title, "muted"))

    def set(self, value) -> None:
        self.value.setText(str(value))


class Thumb(QWidget):
    """Son şişeler şeridindeki küçük fotoğraf."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(92)
        self.setMinimumWidth(84)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.state: State | None = None
        self._pix: QPixmap | None = None

    def set(self, image: np.ndarray, state: State) -> None:
        self.state, self._pix = state, QPixmap.fromImage(to_qimage(image))
        self.setToolTip(state.value)
        self.update()

    def copy_from(self, other: "Thumb") -> None:
        self.state, self._pix = other.state, other._pix
        self.setToolTip(other.toolTip())
        self.update()

    def clear(self) -> None:
        self.state = self._pix = None
        self.setToolTip("")
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(theme.CARD_2))
        if self._pix is None:
            return
        color = QColor(STATE_COLOR[self.state])
        p.save()
        p.setClipPath(path)
        s = max(r.width() / self._pix.width(), r.height() / self._pix.height())
        w, h = self._pix.width() * s, self._pix.height() * s
        p.drawPixmap(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self._pix,
                     QRectF(self._pix.rect()))
        p.fillRect(QRectF(r.x(), r.bottom() - 26, r.width(), 27), QColor(14, 19, 32, 220))
        p.restore()
        draw_icon(p, self.state, QRectF(r.x() + 9, r.bottom() - 20, 14, 14), color)
        p.setPen(color)
        p.setFont(font(12, BOLD))
        p.drawText(QRectF(r.x() + 29, r.bottom() - 26, r.width() - 32, 26),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.state.value)
        p.setPen(QPen(color, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 10, 10)


class Bars(QWidget):
    """Yatay çubuk grafik: (ad, sayı, renk)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, int, str]] = []
        self.setMinimumHeight(150)

    def set(self, rows) -> None:
        self.rows = rows
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = max((n for _, n, _ in self.rows), default=0) or 1
        total = sum(n for _, n, _ in self.rows) or 1
        step = self.height() / max(1, len(self.rows))
        for i, (name, n, color) in enumerate(self.rows):
            y = i * step + step / 2
            p.setFont(font(14, SEMI))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(0, y - 14, 90, 28), Qt.AlignmentFlag.AlignVCenter, name)
            full = self.width() - 200
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            if n:
                p.drawRoundedRect(QRectF(96, y - 9, max(4.0, full * n / top), 18), 4, 4)
            p.setPen(QColor(theme.MUTED))
            p.setFont(font(14))
            p.drawText(QRectF(self.width() - 98, y - 14, 98, 28),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{n}  (%{100 * n / total:.0f})")


class YieldLine(QWidget):
    """Son şişelerde verim: her nokta o ana kadarki sağlam oranı."""

    def __init__(self) -> None:
        super().__init__()
        self.values: list[float] = []
        self.setMinimumHeight(190)

    def set(self, values: list[float]) -> None:
        self.values = values
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(46, 10, self.width() - 60, self.height() - 40)
        p.setFont(font(12))
        for v in (0, 50, 100):
            y = area.bottom() - area.height() * v / 100
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 9, 38, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"%{v}")
        if len(self.values) < 2:
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, "Grafik için en az 2 şişe gerekli")
            return
        pts = [QPointF(area.left() + area.width() * i / (len(self.values) - 1),
                       area.bottom() - area.height() * v / 100) for i, v in enumerate(self.values)]
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawPolyline(pts)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(area.left(), area.bottom() + 6, area.width(), 20), Qt.AlignmentFlag.AlignLeft, "ilk şişe")
        p.drawText(QRectF(area.left(), area.bottom() + 6, area.width(), 20), Qt.AlignmentFlag.AlignRight, "son şişe")
