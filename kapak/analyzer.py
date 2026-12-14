"""Kapak ölçümleri. Arayüzü bilmez; kayıtlı görüntülerle kamerasız test edilebilir."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .calibration import Calibration, Rect

SEARCH = 14          # boyun eşleştirmede izin verilen kayma (piksel)
MOTION_LEVEL = 18    # bir pikselin "değişti" sayılması için gri farkı
LAB_WEIGHT = np.array([0.6, 1.0, 1.0], np.float32)  # parlaklık, renkten daha az önemli


@dataclass
class Measurement:
    motion: float          # bölgede değişen piksellerin oranı
    brightness: float
    presence: float = 0.0  # 0 = boş tutucu gibi, 1 = referans şişe gibi
    neck_score: float = 0.0
    shift: tuple[float, float] = (0.0, 0.0)
    cap_ratio: float = 0.0
    lift: float = 0.0
    gap: float = 0.0
    tilt: float = 0.0
    cap_box: Rect | None = None  # tam karedeki kapak kutusu


def _crop(image: np.ndarray, r: Rect) -> np.ndarray:
    x, y, w, h = r
    return image[y:y + h, x:x + w]


def _lab(bgr: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(bgr, (3, 3), 0)
    return cv2.cvtColor(blurred, cv2.COLOR_BGR2LAB).astype(np.float32)


def _gray(bgr: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)


def _peak(a: float, b: float, c: float) -> float:
    """Üç değerden parabol tepesi: pikselden küçük kaymayı verir."""
    d = a - 2 * b + c
    return 0.0 if abs(d) < 1e-9 else float(np.clip(0.5 * (a - c) / d, -0.5, 0.5))


def _edge_fit(xs: np.ndarray, ys: np.ndarray, center: float) -> tuple[float, float]:
    """Kenara doğru oturtur; parlama gibi aykırı noktaları bir kez ayıklar. (yükseklik, eğim)"""
    k, b = np.polyfit(xs - center, ys, 1)
    err = np.abs(ys - (k * (xs - center) + b))
    keep = err <= max(2.0, 2.5 * float(np.median(err)))
    if keep.sum() >= 8:
        k, b = np.polyfit(xs[keep] - center, ys[keep], 1)
    return float(b), float(np.degrees(np.arctan(k)))


class Analyzer:
    def __init__(self, cal: Calibration) -> None:
        self.cal = cal
        self.region = cal.region()
        rx, ry, _, _ = self.region
        nx, ny, nw, nh = cal.neck_roi
        cx, cy, cw, ch = cal.cap_roi
        self._neck = (nx - rx, ny - ry, nw, nh)
        self._cap = (cx - rx, cy - ry, cw, ch)

        closed, empty = _crop(cal.closed, self.region), _crop(cal.empty, self.region)
        closed_gray, self._empty_gray = _gray(closed), _gray(empty)
        self._template = _crop(closed_gray, self._neck).copy()
        self._neck_diff = max(4.0, float(cv2.absdiff(
            self._template, _crop(self._empty_gray, self._neck)).mean()))

        lab, empty_lab = _lab(closed), _lab(empty)
        inner = (self._cap[0] + cw // 4, self._cap[1] + ch // 3, cw // 2, ch // 3)
        self._cap_color = np.median(_crop(lab, inner).reshape(-1, 3), axis=0)
        back = np.median(_crop(empty_lab, self._cap).reshape(-1, 3), axis=0)
        self.contrast = float(np.linalg.norm((self._cap_color - back) * LAB_WEIGHT))
        self._color_limit = float(np.clip(self.contrast / 2, 10, 45))

        self._previous: np.ndarray | None = None
        if cal.reference is None:
            shape = self._cap_shape(lab, (0.0, 0.0))
            if shape is None:
                raise ValueError("Kapak bulunamadı. Kutuyu kapağın çevresine çizin; "
                                 "kapak rengi arka plandan farklı olmalı.")
            cal.reference = {k: shape[k] for k in ("top", "bottom", "tilt", "area")}
        self.ref = cal.reference

    def _cap_shape(self, lab: np.ndarray, shift: tuple[float, float]) -> dict | None:
        dist = np.linalg.norm((lab - self._cap_color) * LAB_WEIGHT, axis=2)
        mask = (dist < self._color_limit).astype(np.uint8)
        # Arama alanı: kapağın beklenen yeri, yukarı doğru yükselme payıyla.
        x, y, w, h = self._cap
        allowed = np.zeros_like(mask)
        x0, x1 = max(0, int(x + shift[0] - w * 0.25)), int(x + shift[0] + w * 1.25)
        y1 = int(y + shift[1] + h + 2)
        allowed[0:max(0, y1), x0:max(0, x1)] = 1
        mask &= allowed
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        if count < 2:
            return None
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        bx, by, bw, bh, area = (int(v) for v in stats[best])
        if bw < 12 or bh < 6:
            return None
        blob = labels[by:by + bh, bx:bx + bw] == best
        cols = np.arange(int(bw * 0.15), max(int(bw * 0.85), int(bw * 0.15) + 8))
        cols = cols[cols < bw]
        cols = cols[blob[:, cols].any(axis=0)]
        if len(cols) < 8:
            return None
        part = blob[:, cols]
        top = by + part.argmax(axis=0).astype(np.float64)
        bottom = by + bh - 1 - part[::-1].argmax(axis=0).astype(np.float64)
        center = bx + bw / 2
        top_y, top_tilt = _edge_fit(bx + cols, top, center)
        bottom_y, _ = _edge_fit(bx + cols, bottom, center)
        return {"top": top_y, "bottom": bottom_y, "tilt": top_tilt, "area": float(area),
                "box": (bx, by, bw, bh)}

    def measure(self, image: np.ndarray) -> Measurement:
        crop = _crop(image, self.region)
        gray = _gray(crop)
        motion = 1.0
        if self._previous is not None:
            motion = float((cv2.absdiff(gray, self._previous) > MOTION_LEVEL).mean())
        self._previous = gray
        m = Measurement(motion=motion, brightness=float(gray.mean()))

        nx, ny, nw, nh = self._neck
        here = _crop(gray, self._neck)
        m.presence = float(cv2.absdiff(here, _crop(self._empty_gray, self._neck)).mean()) / self._neck_diff

        sx, sy = max(0, nx - SEARCH), max(0, ny - SEARCH)
        area = gray[sy:ny + nh + SEARCH, sx:nx + nw + SEARCH]
        scores = cv2.matchTemplate(area, self._template, cv2.TM_CCOEFF_NORMED)
        _, best, _, (px, py) = cv2.minMaxLoc(scores)
        m.neck_score = float(best) if np.isfinite(best) else 0.0
        fx = _peak(*scores[py, px - 1:px + 2]) if 0 < px < scores.shape[1] - 1 else 0.0
        fy = _peak(*scores[py - 1:py + 2, px]) if 0 < py < scores.shape[0] - 1 else 0.0
        m.shift = (sx + px + fx - nx, sy + py + fy - ny)

        shape = self._cap_shape(_lab(crop), m.shift if m.neck_score > 0.5 else (0.0, 0.0))
        if shape:
            rx, ry, _, _ = self.region
            bx, by, bw, bh = shape["box"]
            m.cap_box = (rx + bx, ry + by, bw, bh)
            m.cap_ratio = shape["area"] / self.ref["area"]
            m.lift = self.ref["top"] - (shape["top"] - m.shift[1])
            m.gap = self.ref["bottom"] - (shape["bottom"] - m.shift[1])
            m.tilt = shape["tilt"] - self.ref["tilt"]
        return m
