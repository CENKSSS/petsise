"""Kamera okuma. Tek kural: kuyruk yok, her zaman yalnızca en yeni kare tutulur."""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

C270_VID, C270_PID = 0x046D, 0x0825


@dataclass
class CameraInfo:
    index: int
    backend: int
    name: str
    is_c270: bool


def list_cameras() -> list[CameraInfo]:
    from cv2_enumerate_cameras import enumerate_cameras

    found = []
    for c in enumerate_cameras(cv2.CAP_DSHOW):
        is_c270 = (c.vid == C270_VID and c.pid == C270_PID) or "c270" in (c.name or "").lower()
        found.append(CameraInfo(c.index, c.backend, c.name or f"Kamera {c.index}", is_c270))
    return found


@dataclass
class Frame:
    image: np.ndarray
    time: float  # karenin programa ulaştığı an (perf_counter)
    seq: int


class LatestFrame:
    """Yalnızca son kareyi tutan kutu. Yeni kare eskisinin üstüne yazılır."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._frame: Frame | None = None

    def put(self, image: np.ndarray) -> None:
        with self._cond:
            seq = self._frame.seq + 1 if self._frame else 1
            self._frame = Frame(image, time.perf_counter(), seq)
            self._cond.notify_all()

    def wait_newer(self, seq: int, timeout: float = 0.2) -> Frame | None:
        with self._cond:
            self._cond.wait_for(lambda: self._frame is not None and self._frame.seq > seq, timeout)
            return self._frame if self._frame and self._frame.seq > seq else None


class CameraSource(threading.Thread):
    """Seçilen kamerayı sürekli okur; bağlantı koparsa her saniye yeniden dener."""

    def __init__(self, name: str, box: LatestFrame, size=(1280, 720), exposure: int | None = None) -> None:
        super().__init__(daemon=True, name="kamera")
        self.camera_name = name
        self.box = box
        self.size = size
        self.exposure = exposure
        self.connected = False
        self.message = "Kamera aranıyor"
        self._stop_event = threading.Event()
        self._commands: queue.Queue = queue.Queue()

    def stop(self) -> None:
        self._stop_event.set()

    def set_exposure(self, value: int | None) -> None:
        """None = otomatik pozlama."""
        self.exposure = value
        self._commands.put(value)

    def _apply_exposure(self, cap: cv2.VideoCapture, value: int | None) -> None:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1 if value is None else 0)
        if value is not None:
            cap.set(cv2.CAP_PROP_EXPOSURE, value)
        cap.set(cv2.CAP_PROP_AUTO_WB, 1 if value is None else 0)

    def _open(self) -> cv2.VideoCapture | None:
        # Başka bir kameraya asla kendiliğinden geçilmez.
        info = next((c for c in list_cameras() if c.name == self.camera_name), None)
        if info is None:
            self.message = f"“{self.camera_name}” bağlı değil"
            return None
        # Ayarlar açılışta birlikte verilir. Sonradan tek tek verilince C270 sıkıştırmasız
        # moda düşüyor ve 720p'de 30 yerine 7,5 kare/sn veriyor.
        cap = cv2.VideoCapture(info.index, info.backend, [
            cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"),
            cv2.CAP_PROP_FRAME_WIDTH, self.size[0], cv2.CAP_PROP_FRAME_HEIGHT, self.size[1],
            cv2.CAP_PROP_FPS, 30])
        if not cap.isOpened():
            cap.release()
            self.message = "Kamera açılamadı; başka bir program kullanıyor olabilir"
            return None
        self._apply_exposure(cap, self.exposure)
        return cap

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                cap = self._open()
            except Exception as exc:  # sürücü hatası programı kapatmasın, ekranda görünsün
                self.message = f"Kamera hatası: {exc}"
                cap = None
            if cap is None:
                self.connected = False
                self._stop_event.wait(1.0)
                continue
            failures = 0
            while not self._stop_event.is_set():
                while not self._commands.empty():
                    self._apply_exposure(cap, self._commands.get())
                ok, image = cap.read()
                if not ok or image is None:
                    failures += 1
                    if failures >= 10:
                        break
                    time.sleep(0.02)
                    continue
                failures = 0
                self.connected = True
                self.message = "Bağlı"
                self.box.put(image)
            cap.release()
            self.connected = False
            if not self._stop_event.is_set():
                self.message = "Kamera bağlantısı koptu, yeniden deneniyor"
                self._stop_event.wait(1.0)


class DemoSource(threading.Thread):
    """Kamerasız deneme için yapay görüntü üretir. Arayüzde SİMÜLASYON diye görünür."""

    STEPS = [
        ("bos", 1.2), ("kapali", 2.5), ("bos", 1.0), ("yarim", 2.5), ("bos", 1.0),
        ("acik", 2.5), ("bos", 1.0), ("egik", 2.5), ("bos", 1.0), ("kapali", 2.5),
    ]

    def __init__(self, box: LatestFrame) -> None:
        super().__init__(daemon=True, name="simulasyon")
        self.camera_name = "SİMÜLASYON"
        self.box = box
        self.connected = True
        self.message = "Simülasyon"
        self.exposure = None
        self._stop_event = threading.Event()
        self.forced: str | None = None

    def stop(self) -> None:
        self._stop_event.set()

    def set_exposure(self, value: int | None) -> None:
        self.exposure = value

    def run(self) -> None:
        from .scene import render

        rng = np.random.default_rng(1)
        # Çizim yavaş (~90 ms); sahneler bir kez çizilip saklanır ki 30 kare/sn'ye ulaşılsın.
        shifts = [(0, 0), (2, -1), (-2, 2)]
        scenes = {(s, d): render(s, shift=d, rng=rng) for s in {n for n, _ in self.STEPS} for d in shifts}
        step, started, shift = 0, time.perf_counter(), shifts[0]
        while not self._stop_event.is_set():
            t0 = time.perf_counter()
            if t0 - started > self.STEPS[step][1]:
                step, started = (step + 1) % len(self.STEPS), t0
                shift = shifts[int(rng.integers(3))]
            self.box.put(scenes[self.forced or self.STEPS[step][0], shift])
            self._stop_event.wait(max(0.0, 1 / 30 - (time.perf_counter() - t0)))
