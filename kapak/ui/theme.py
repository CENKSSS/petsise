from PySide6.QtGui import QColor, QFont

from ..decision import State

BG, CARD, CARD_2, LINE = "#0E1320", "#171E2E", "#1F2840", "#26304A"
TEXT, MUTED, ACCENT = "#E8ECF5", "#8E9AB5", "#4C8DFF"

STATE_COLOR = {
    State.KAPALI: "#2ECC8F", State.YARIM: "#FFB020", State.ACIK: "#FF5A5F",
    State.SISE_YOK: "#6B7690", State.BEKLENIYOR: "#4C8DFF", State.BELIRSIZ: "#A78BFA",
}

FAMILIES = ["Segoe UI Variable Display", "Segoe UI"]


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FAMILIES)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def mix(a: str | QColor, b: str | QColor, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in
                    ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue()))))


QSS = f"""
* {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#page, QWidget#root {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#title {{ font-size: 24px; font-weight: 600; }}
QLabel#h2 {{ font-size: 16px; font-weight: 600; }}
QLabel#brand {{ font-size: 18px; font-weight: 700; }}
QLabel#banner {{ background: #3A2A12; color: #FFD591; border-radius: 10px; padding: 10px 14px; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#bar {{ background: {CARD}; border: none; border-bottom: 1px solid {LINE}; }}
QPushButton {{ background: {CARD_2}; border: 1px solid {LINE}; border-radius: 10px; padding: 9px 16px; }}
QPushButton:hover {{ background: #2A3554; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: #5A6580; background: {CARD}; }}
QPushButton#primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: #08101F; font-weight: 600; }}
QPushButton#primary:hover {{ background: #6BA1FF; }}
QPushButton#primary:disabled {{ background: {CARD_2}; border-color: {LINE}; color: #5A6580; }}
QPushButton#nav {{ background: transparent; border: none; color: {MUTED}; padding: 10px 16px; font-weight: 600; }}
QPushButton#nav:hover {{ color: {TEXT}; background: {CARD_2}; }}
QPushButton#nav:checked {{ color: {TEXT}; background: {CARD_2}; }}
QPushButton#nav:focus {{ border: 1px solid {LINE}; }}
QComboBox, QLineEdit {{ background: {CARD_2}; border: 1px solid {LINE}; border-radius: 10px; padding: 8px 12px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {CARD_2}; border: 1px solid {LINE}; selection-background-color: {ACCENT}; }}
QCheckBox {{ spacing: 10px; background: transparent; }}
QSlider::groove:horizontal {{ height: 6px; background: {LINE}; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; background: {ACCENT}; }}
QSlider::handle:horizontal:disabled {{ background: #5A6580; }}
QTableWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; gridline-color: {LINE}; }}
QTableWidget::item {{ padding: 8px; }}
QTableWidget::item:selected {{ background: {CARD_2}; color: {TEXT}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {CARD}; color: {MUTED}; border: none;
  border-bottom: 1px solid {LINE}; padding: 10px 8px; font-weight: 600; }}
QTableCornerButton::section {{ background: {CARD}; border: none; }}
QScrollArea, QWidget#viewport {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {CARD_2}; border: 1px solid {LINE}; }}
"""
