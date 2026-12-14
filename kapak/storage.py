"""SQLite ve fotoğraf kaydı. Yazma işleri ayrı iş parçacığında yapılır, canlı görüntüyü bekletmez."""
from __future__ import annotations

import csv
import queue
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import numpy as np

from .analyzer import Measurement
from .calibration import write_image
from .decision import State

SCHEMA = """
CREATE TABLE IF NOT EXISTS kontroller(
  no INTEGER PRIMARY KEY AUTOINCREMENT, zaman TEXT, oturum TEXT, sonuc TEXT, guven REAL,
  yukselme REAL, bosluk REAL, egiklik REAL, kapak_alani REAL, karar_ms REAL, foto TEXT);
CREATE TABLE IF NOT EXISTS testler(
  no INTEGER PRIMARY KEY AUTOINCREMENT, zaman TEXT, test TEXT, dogru TEXT, program TEXT,
  yukselme REAL, bosluk REAL, egiklik REAL, kapak_alani REAL, foto TEXT);
"""


class Storage:
    def __init__(self, folder: Path) -> None:
        self.photos = folder / "fotograflar"
        self.photos.mkdir(parents=True, exist_ok=True)
        self.path = folder / "kapak.db"
        self.error = ""
        with self._connect() as db:
            db.executescript(SCHEMA)
        db.close()
        self._last_no: int | None = None
        self._jobs: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True, name="kayit")
        self._thread.start()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def _run(self) -> None:
        db = self._connect()
        while (job := self._jobs.get()) is not None:
            try:
                with db:
                    job(db)
                self.error = ""
            except (OSError, sqlite3.Error) as exc:
                self.error = f"Kayıt yapılamadı: {exc}"
            finally:
                self._jobs.task_done()
        db.close()
        self._jobs.task_done()

    def flush(self) -> None:
        self._jobs.join()

    def close(self) -> None:
        self._jobs.put(None)
        self._thread.join(timeout=5)

    def _photo(self, prefix: str, image: np.ndarray) -> str:
        name = f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.jpg"
        write_image(self.photos / name, image)
        return name

    @staticmethod
    def _values(m: Measurement) -> tuple:
        return round(m.lift, 2), round(m.gap, 2), round(m.tilt, 2), round(m.cap_ratio, 3)

    def add_check(self, session: str, state: State, margin: float, m: Measurement, ms: float,
                  image: np.ndarray) -> None:
        now = datetime.now().isoformat(" ", "seconds")

        def job(db):
            photo = self._photo("sise", image)
            cur = db.execute(
                "INSERT INTO kontroller(zaman,oturum,sonuc,guven,yukselme,bosluk,egiklik,kapak_alani,karar_ms,foto)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (now, session, state.value, round(margin, 3), *self._values(m), round(ms), photo))
            self._last_no = cur.lastrowid
        self._jobs.put(job)

    def update_check(self, state: State, margin: float, m: Measurement, ms: float, image: np.ndarray) -> None:
        def job(db):
            if self._last_no is None:
                return
            photo = self._photo("sise", image)
            db.execute(
                "UPDATE kontroller SET sonuc=?,guven=?,yukselme=?,bosluk=?,egiklik=?,kapak_alani=?,karar_ms=?,foto=?"
                " WHERE no=?",
                (state.value, round(margin, 3), *self._values(m), round(ms), photo, self._last_no))
        self._jobs.put(job)

    def add_test(self, name: str, truth: State, program: State, m: Measurement, image: np.ndarray) -> None:
        now = datetime.now().isoformat(" ", "seconds")

        def job(db):
            db.execute(
                "INSERT INTO testler(zaman,test,dogru,program,yukselme,bosluk,egiklik,kapak_alani,foto)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (now, name, truth.value, program.value, *self._values(m), self._photo("test", image)))
        self._jobs.put(job)

    def save_photo(self, image: np.ndarray) -> None:
        self._jobs.put(lambda db: self._photo("elle", image))

    def delete_last_test(self, name: str) -> None:
        self._jobs.put(lambda db: db.execute(
            "DELETE FROM testler WHERE no=(SELECT MAX(no) FROM testler WHERE test=?)", (name,)))

    def _read(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        db = self._connect()
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def checks(self, session: str | None = None, state: str | None = None, limit: int = 300) -> list[sqlite3.Row]:
        where, args = [], []
        if session:
            where.append("oturum=?"); args.append(session)
        if state:
            where.append("sonuc=?"); args.append(state)
        clause = " WHERE " + " AND ".join(where) if where else ""
        return self._read(f"SELECT * FROM kontroller{clause} ORDER BY no DESC LIMIT ?", (*args, limit))

    def tests(self, name: str) -> list[sqlite3.Row]:
        return self._read("SELECT * FROM testler WHERE test=? ORDER BY no", (name,))

    def test_names(self) -> list[str]:
        return [r["test"] for r in self._read("SELECT test FROM testler GROUP BY test ORDER BY MAX(no) DESC")]

    def export_csv(self, table: str, path: Path) -> int:
        assert table in ("kontroller", "testler")
        rows = self._read(f"SELECT * FROM {table} ORDER BY no")
        # Noktalı virgül ve utf-8-sig: Türkçe Excel dosyayı doğru açsın diye.
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            out = csv.writer(f, delimiter=";")
            if rows:
                out.writerow(rows[0].keys())
            for r in rows:
                out.writerow([str(v).replace(".", ",") if isinstance(v, float) else v for v in r])
        return len(rows)
