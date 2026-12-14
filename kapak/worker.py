"""İşleme iş parçacığı: en yeni kareyi alır, ölçer, karar verir, arayüze haber verir."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, Signal

from .analyzer import Analyzer, Measurement
from .camera import LatestFrame
from .decision import BottleCounter, Decision, State, Voter, classify


@dataclass
class Result:
    image: np.ndarray
    time: float                        # karenin programa ulaştığı an
    fps: float
    process_ms: float
    measurement: Measurement | None    # ayar yapılmadıysa None
    decision: Decision | None          # oylamadan geçmiş karar
    event: tuple[str, float] | None    # ("yeni"|"degisti", karar süresi sn)


class Worker(QObject):
    ready = Signal()
    event = Signal(object)  # Result; olaylar asla atlanmaz

    def __init__(self, box: LatestFrame) -> None:
        super().__init__()
        self.box = box
        self.latest: Result | None = None
        self._pending = False
        self._lock = threading.Lock()
        self._analyzer: Analyzer | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="isleme")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def set_analyzer(self, analyzer: Analyzer | None) -> None:
        self._analyzer = analyzer  # tek atama; işleme bir sonraki karede yenisini görür

    def take(self) -> Result | None:
        """Arayüz en son sonucu alır. Arayüz yavaşsa aradaki kareler birikmez, atlanır."""
        with self._lock:
            self._pending = False
            return self.latest

    def _run(self) -> None:
        seq, current = 0, None
        voter, counter = Voter(), BottleCounter()
        times: deque[float] = deque(maxlen=30)
        while not self._stop.is_set():
            frame = self.box.wait_newer(seq)
            if frame is None:
                continue
            seq = frame.seq
            times.append(frame.time)
            fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 0.0

            analyzer = self._analyzer
            if analyzer is not current:
                current, voter, counter = analyzer, Voter(), BottleCounter()
            t0 = time.perf_counter()
            m = d = event = None
            h, w = frame.image.shape[:2]
            if analyzer is not None and (w, h) == analyzer.cal.size:
                m = analyzer.measure(frame.image)
                raw = classify(m, analyzer.cal.limits)
                d = voter.add(raw)
                event = counter.update(d.state, time.perf_counter(), raw.state is State.BEKLENIYOR)
            result = Result(frame.image, frame.time, fps, (time.perf_counter() - t0) * 1000, m, d, event)
            with self._lock:
                self.latest = result
                notify, self._pending = not self._pending, True
            if notify:
                self.ready.emit()
            if event:
                self.event.emit(result)
