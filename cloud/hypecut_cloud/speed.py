"""Замеры скорости: сколько секунд от момента в эфире до готового клипа и сколько работы процессора уходит на час стрима.
Пишется в data/timings.csv (каждый клип) и data/speed.json (анализ эфира), сводка отдаётся на экран «Скорость»."""
from __future__ import annotations

import csv
import json
import os
import statistics
import threading
import time
from pathlib import Path

FIELDS = ["time", "channel", "clip", "kind", "clip_seconds", "wait_postroll", "cut", "speech", "title", "deliver",
          "after_moment_end", "moment_to_clip"]


class Speed:
    def __init__(self, data_dir: Path):
        self.csv = data_dir / "timings.csv"
        self.json = data_dir / "speed.json"
        self._lock = threading.Lock()
        self._last_save = 0.0
        self.live = {"stream_seconds": 0.0, "analysis_seconds": 0.0}
        try:
            self.live.update(json.loads(self.json.read_text()))
        except (OSError, ValueError):
            pass

    def segment(self, stream_seconds: float, analysis_seconds: float) -> None:
        """Каждый кусок эфира: сколько секунд записано и сколько ушло на разбор звука."""
        with self._lock:
            self.live["stream_seconds"] += stream_seconds
            self.live["analysis_seconds"] += analysis_seconds
            if time.time() - self._last_save > 60:
                self._last_save = time.time()
                try:
                    self.json.write_text(json.dumps(self.live))
                except OSError:
                    pass

    def clip(self, row: dict) -> None:
        with self._lock:
            new = not self.csv.exists()
            try:
                with self.csv.open("a", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
                    if new:
                        w.writeheader()
                    w.writerow({k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()})
            except OSError:
                pass

    def summary(self) -> dict:
        rows: list[dict] = []
        try:
            with self.csv.open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except OSError:
            pass
        auto = [r for r in rows if r.get("kind") != "user"]

        def med(key: str, rs=rows) -> float | None:
            vals = [float(r[key]) for r in rs if r.get(key) not in (None, "")]
            return round(statistics.median(vals), 1) if vals else None

        work = [sum(float(r.get(k) or 0) for k in ("cut", "speech", "title")) for r in rows]
        clip_sec = sum(float(r.get("clip_seconds") or 0) for r in rows)
        hours = self.live["stream_seconds"] / 3600
        return {
            "clips": len(rows),
            "moment_to_clip": med("moment_to_clip", auto),      # от момента в эфире до клипа в приложении
            "after_moment_end": med("after_moment_end"),         # после конца клипа: чистая скорость обработки
            "wait_postroll": med("wait_postroll", auto),         # ждём хвост клипа (10 с после момента), это не обработка
            "cut": med("cut"), "speech": med("speech"), "title": med("title"), "deliver": med("deliver"),
            # сколько секунд работы на 1 секунду готового клипа (для оценки цены)
            "work_per_clip_second": round(sum(work) / clip_sec, 2) if clip_sec else None,
            "stream_hours": round(hours, 2),
            # анализ эфира (звук по кускам): секунд работы на час стрима
            "analysis_per_stream_hour": round(self.live["analysis_seconds"] / hours, 1) if hours > 0.01 else None,
            "cpu_count": os.cpu_count(),
            "file": str(self.csv),
        }
