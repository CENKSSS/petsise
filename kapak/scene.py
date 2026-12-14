"""Yapay şişe görüntüsü. Yalnızca otomatik testler ve simülasyon modu kullanır;
gerçek doğruluk sonuçları bununla ölçülmez."""
from __future__ import annotations

import cv2
import numpy as np

W, H = 1280, 720
CX, CAP_BOTTOM = 640, 330
CAP_W, CAP_H = 150, 88
CAP_ROI = (CX - CAP_W // 2 - 4, CAP_BOTTOM - CAP_H - 22, CAP_W + 8, CAP_H + 28)
NECK_ROI = (CX - 95, CAP_BOTTOM + 8, 190, 110)

LIFT = {"kapali": 0, "yarim": 9, "egik": 4}
TILT = {"kapali": 0.0, "yarim": 0.0, "egik": 6.0}


def render(state: str, shift=(0, 0), lift: float | None = None, tilt: float | None = None,
           light: float = 1.0, noise: float = 2.0, cap_bgr=(190, 95, 25), rng=None) -> np.ndarray:
    rng = rng or np.random.default_rng(0)
    img = np.full((H, W, 3), (208, 212, 214), np.uint8)
    cv2.rectangle(img, (0, 640), (W, H), (150, 158, 165), -1)
    if state != "bos":
        dx, dy = shift
        cx, base = CX + dx, CAP_BOTTOM + dy
        body, edge = (200, 190, 172), (140, 122, 100)
        cv2.rectangle(img, (cx - 58, base - 62), (cx + 58, base + 16), body, -1)
        for i in range(3):  # vida dişleri
            cv2.line(img, (cx - 58, base - 50 + i * 18), (cx + 58, base - 44 + i * 18), edge, 3)
        cv2.ellipse(img, (cx, base - 62), (58, 14), 0, 0, 360, edge, 3)
        cv2.rectangle(img, (cx - 74, base + 12), (cx + 74, base + 26), edge, -1)  # boyun halkası
        pts = np.array([(cx - 58, base + 26), (cx + 58, base + 26), (cx + 175, base + 160),
                        (cx + 175, 660), (cx - 175, 660), (cx - 175, base + 160)], np.int32)
        cv2.fillPoly(img, [pts], body)
        cv2.polylines(img, [pts], True, edge, 3)
        if state != "acik":
            up = LIFT[state] if lift is None else lift
            ang = TILT[state] if tilt is None else tilt
            layer, mask = img.copy(), np.zeros((H, W), np.uint8)
            top = base - CAP_H
            x0, x1 = cx - CAP_W // 2, cx + CAP_W // 2
            for target, color in ((layer, cap_bgr), (mask, 255)):
                cv2.rectangle(target, (x0, top), (x1, base), color, -1)
                cv2.ellipse(target, (cx, top), (CAP_W // 2, 16), 0, 0, 360, color, -1)
            for x in range(x0 + 10, x1, 14):
                cv2.line(layer, (x, top + 22), (x, base - 4), tuple(int(c * 0.88) for c in cap_bgr), 2)
            m = cv2.getRotationMatrix2D((cx, base), ang, 1.0)
            m[1, 2] -= up
            layer = cv2.warpAffine(layer, m, (W, H), borderMode=cv2.BORDER_REPLICATE)
            mask = cv2.warpAffine(mask, m, (W, H))
            a = (mask[..., None] / 255.0).astype(np.float32)
            img = (layer * a + img * (1 - a)).astype(np.uint8)
    out = cv2.GaussianBlur(img, (5, 5), 0).astype(np.float32) * light
    if noise:
        out += rng.normal(0, noise, (H // 2, W // 2, 1)).repeat(2, 0).repeat(2, 1)
    return np.clip(out, 0, 255).astype(np.uint8)
