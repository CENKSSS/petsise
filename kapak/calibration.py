"""Ayar verisi: referans görüntüler, kutular ve sınır değerleri."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

Rect = tuple[int, int, int, int]  # x, y, genişlik, yükseklik


@dataclass
class Limits:
    lift: float = 5.0        # piksel
    gap: float = 5.0         # piksel
    tilt: float = 3.0        # derece
    cap_min: float = 0.45    # kapalı kapağa göre renk alanı oranı


@dataclass
class Calibration:
    cap_roi: Rect
    neck_roi: Rect
    empty: np.ndarray
    closed: np.ndarray
    limits: Limits = field(default_factory=Limits)
    reference: dict | None = None  # kapalı kapağın üst/alt/eğim/alan değerleri
    camera: str = ""
    exposure: int | None = None
    complete: bool = False

    @property
    def size(self) -> tuple[int, int]:
        return self.closed.shape[1], self.closed.shape[0]

    def region(self) -> Rect:
        """Kapak ve boynu, kapağın yükselme payıyla birlikte içine alan bölge."""
        cx, cy, cw, ch = self.cap_roi
        nx, ny, nw, nh = self.neck_roi
        w, h = self.size
        x0 = max(0, min(cx - cw // 3, nx - 16))
        y0 = max(0, min(cy - int(ch * 0.7), ny - 16))
        x1 = min(w, max(cx + cw + cw // 3, nx + nw + 16))
        y1 = min(h, max(cy + ch, ny + nh + 16))
        return x0, y0, x1 - x0, y1 - y0

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        for name, image in (("bos", self.empty), ("kapali", self.closed)):
            write_image(folder / f"{name}.png", image)
        meta = {
            "cap_roi": self.cap_roi, "neck_roi": self.neck_roi, "limits": asdict(self.limits),
            "reference": self.reference, "camera": self.camera, "exposure": self.exposure,
            "complete": self.complete,
        }
        (folder / "ayar.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> "Calibration | None":
        path = folder / "ayar.json"
        if not path.exists():
            return None
        meta = json.loads(path.read_text(encoding="utf-8"))
        empty, closed = read_image(folder / "bos.png"), read_image(folder / "kapali.png")
        if empty is None or closed is None:
            return None
        return cls(tuple(meta["cap_roi"]), tuple(meta["neck_roi"]), empty, closed, Limits(**meta["limits"]),
                   meta["reference"], meta["camera"], meta["exposure"], meta["complete"])


# cv2.imread/imwrite, yolda Türkçe harf varsa Windows'ta çalışmaz; bu yüzden baytlar elle okunur.
def write_image(path: Path, image: np.ndarray) -> None:
    ok, data = cv2.imencode(path.suffix, image)
    if not ok:
        raise OSError(f"Fotoğraf kodlanamadı: {path.name}")
    path.write_bytes(data.tobytes())


def read_image(path: Path) -> np.ndarray | None:
    if not path.exists():
        return None
    return cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


@dataclass
class FitReport:
    limits: Limits
    detected: int     # yarım örneklerin kaçı sınırları geçiyor
    total: int
    open_ok: bool     # açık ile kapaklı örnekler ayrılıyor mu

    @property
    def ok(self) -> bool:
        return self.total > 0 and self.detected / self.total >= 0.9 and self.open_ok


# Bu değerlerin altındaki farklar görüntü gürültüsüyle karışır.
MIN_MARGIN = {"lift": 2.0, "gap": 2.0, "tilt": 1.5}


def fit_limits(closed: list, half: list, opened: list) -> FitReport:
    """Örneklerden sınırları çıkarır: kapalıların en büyüğü ile yarımların en küçüğünün ortası."""
    limits = Limits()
    for name, margin in MIN_MARGIN.items():
        top = max(0.0, max(abs(getattr(m, name)) for m in closed))
        above = [abs(getattr(m, name)) for m in half if abs(getattr(m, name)) >= top + margin]
        setattr(limits, name, (top + min(above)) / 2 if above else top + margin * 2)
    detected = sum(
        any(abs(getattr(m, n)) > getattr(limits, n) for n in MIN_MARGIN) for m in half
    )
    capped = min(m.cap_ratio for m in closed + half)
    bare = max(m.cap_ratio for m in opened)
    limits.cap_min = (capped + bare) / 2
    return FitReport(limits, detected, len(half), capped - bare > 0.25)
