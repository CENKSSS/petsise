"""Ölçümden karara: sınırlar, 7 kare oylaması ve şişe sayma."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from enum import Enum

from .analyzer import Measurement
from .calibration import Limits

MOTION_LIMIT = 0.012   # bölgenin %1,2'sinden fazlası değiştiyse hareket var
PRESENCE_MIN = 0.35
NECK_MIN = 0.55
DARK_LIMIT = 30


class State(str, Enum):
    KAPALI = "KAPALI"
    YARIM = "YARIM"
    ACIK = "AÇIK"
    SISE_YOK = "ŞİŞE YOK"
    BEKLENIYOR = "BEKLENİYOR"
    BELIRSIZ = "BELİRSİZ"


FINAL = (State.KAPALI, State.YARIM, State.ACIK)


@dataclass
class Decision:
    state: State
    margin: float = 0.0  # 0..1: ölçümün sınıra uzaklığı (olasılık değildir)
    reason: str = ""


def _tr(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def classify(m: Measurement, limits: Limits) -> Decision:
    if m.motion > MOTION_LIMIT:
        return Decision(State.BEKLENIYOR, reason="Hareket var, durması bekleniyor")
    if m.brightness < DARK_LIMIT:
        return Decision(State.BELIRSIZ, reason="Görüntü çok karanlık, ışığı açın")
    if m.presence < PRESENCE_MIN:
        return Decision(State.SISE_YOK, reason="Şişeyi tutucuya koyun")
    if m.neck_score < NECK_MIN:
        return Decision(State.BELIRSIZ, reason="Şişeyi düzgün koyun. Düzelmezse yeniden öğretin (K)")

    band = 0.08
    if m.cap_ratio < limits.cap_min - band:
        return Decision(State.ACIK, min(1.0, (limits.cap_min - m.cap_ratio) / limits.cap_min),
                        "Kapak görünmüyor")
    if m.cap_ratio < limits.cap_min + band:
        return Decision(State.BELIRSIZ, reason="Kapağın yalnızca bir kısmı görünüyor")

    checks = [
        (abs(m.lift) / limits.lift, f"Kapak {_tr(abs(m.lift))} piksel {'yüksekte' if m.lift > 0 else 'alçakta'} "
                                    f"(sınır {_tr(limits.lift)})"),
        (abs(m.gap) / limits.gap, f"Kapağın altı {_tr(abs(m.gap))} piksel kaymış (sınır {_tr(limits.gap)})"),
        (abs(m.tilt) / limits.tilt, f"Kapak {_tr(abs(m.tilt))}° eğik (sınır {_tr(limits.tilt)}°)"),
    ]
    worst, text = max(checks, key=lambda c: c[0])
    if worst > 1.1:
        return Decision(State.YARIM, min(1.0, 0.5 + (worst - 1) / 2), text)
    if worst > 0.9:
        # Sınırın hemen yanında asla KAPALI denmez.
        return Decision(State.BELIRSIZ, reason="Sınıra çok yakın. " + text)
    return Decision(State.KAPALI, min(1.0, 1 - worst / 2), "Kapak düz ve yerine oturmuş")


class Voter:
    """Son 7 karenin en az 5'i aynı şeyi demeden sonuç değişmez."""

    def __init__(self, size: int = 7, need: int = 5) -> None:
        self.votes: deque[Decision] = deque(maxlen=size)
        self.need = need
        self.current = Decision(State.BEKLENIYOR, reason="Başlıyor")
        self._moving = 0

    def add(self, d: Decision) -> Decision:
        if d.state is State.BEKLENIYOR:
            self._moving += 1
            if self._moving >= 2:  # tek karelik titreme sayılmaz
                self.votes.clear()
                self.current = d
            return self.current
        self._moving = 0
        self.votes.append(d)
        state, count = Counter(v.state for v in self.votes).most_common(1)[0]
        if count >= self.need:
            self.current = next(v for v in reversed(self.votes) if v.state is state)
        return self.current


class BottleCounter:
    """Her şişeyi bir kez sayar. Şişe kaldırılmadan durum değişirse aynı kayıt güncellenir."""

    def __init__(self) -> None:
        self._active: State | None = None
        self._last_motion: float | None = None

    def update(self, stable: State, now: float, moving: bool = False) -> tuple[str, float] | None:
        """('yeni' | 'degisti', karar süresi sn) ya da None döner."""
        if moving:
            self._last_motion = now
        if stable is State.SISE_YOK:
            self._active = None
            return None
        if stable not in FINAL or stable is self._active:
            return None
        kind = "yeni" if self._active is None else "degisti"
        self._active = stable
        return kind, now - self._last_motion if self._last_motion is not None else 0.0
