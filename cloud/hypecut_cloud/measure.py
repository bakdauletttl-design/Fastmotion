"""Замеры себестоимости: отчёт по каждой обработанной записи (эфир или длинное видео).

Для каждой записи в data/reports/ лежит JSON-файл:
  сколько длилась запись, сколько минут шла обработка, сколько моментов найдено,
  нагрузка процессора и памяти (среднее и пик), была ли нейросеть и сколько токенов,
  и для каждого момента отметка «хороший / плохой клип».
Сводку и цену часа считает hypecut_cloud.measure_report (скрипт и страница /measure).

Включается само в тестовом режиме (DEV_LOGIN=1) или переменной HYPECUT_MEASURE=1.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

VERSION = 1
METER: "Meter | None" = None
# какая запись сейчас работает: asyncio.to_thread копирует это значение в поток,
# поэтому вызовы нейросети внутри обработки сами попадают в нужный отчёт
CURRENT: ContextVar[str | None] = ContextVar("hypecut_measure", default=None)


def enabled() -> bool:
    return os.environ.get("HYPECUT_MEASURE", os.environ.get("DEV_LOGIN", "0")) not in ("", "0", "false", "no")


def setup(data_dir: Path, interval: float = 5.0) -> "Meter":
    global METER
    METER = Meter(data_dir, interval)
    return METER


def _safe(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s)[:80]


def _now_iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or time.time()).isoformat(timespec="seconds")


def _ensure_psutil() -> None:
    """psutil нужен для нагрузки процессора и памяти. На старой установке его нет: ставим тихо через tools/uv.exe."""
    try:
        import psutil  # noqa: F401
        return
    except ImportError:
        pass
    import subprocess
    for base in [Path(p) for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]:
        uv = base.parent / "tools" / ("uv.exe" if os.name == "nt" else "uv")
        if uv.exists():
            try:
                subprocess.run([str(uv), "pip", "install", "--python", sys.executable, "psutil"],
                               capture_output=True, timeout=300)
                import psutil  # noqa: F401
                log.info("Замеры: psutil установлен")
            except Exception as e:  # noqa: BLE001
                log.warning("Замеры: psutil не установился (%s), память не будет видна", e)
            return


class _Load:
    """Нагрузка всего HypeCut: сам сервер и его дочерние процессы (ffmpeg и т.п.)."""

    def __init__(self):
        self.cores = os.cpu_count() or 1
        self.ram_total_mb = None
        self._procs: dict[int, object] = {}
        self._t = time.time()
        self._cpu = sum(os.times()[:2])
        try:
            import psutil
            self.ps = psutil
            self.me = psutil.Process()
            self.ram_total_mb = round(psutil.virtual_memory().total / 2 ** 20)
            psutil.cpu_percent(None)
            self.me.cpu_percent(None)  # первый замер процесса всегда 0: делаем его заранее
            self._procs = {self.me.pid: self.me}
        except Exception:  # noqa: BLE001
            self.ps = None

    def sample(self) -> dict:
        """cpu: % от всего процессора (100 = все ядра заняты), ram: МБ у HypeCut, sys_cpu: весь компьютер."""
        if self.ps is None:  # без psutil: только процессор самого сервера, без ffmpeg и памяти
            now, cpu = time.time(), sum(os.times()[:2])
            pct = 100 * (cpu - self._cpu) / max(1e-6, now - self._t) / self.cores
            self._t, self._cpu = now, cpu
            return {"cpu": min(100.0, pct), "ram": None, "sys_cpu": None}
        ps = self.ps
        try:
            procs = [self.me, *self.me.children(recursive=True)]
        except Exception:  # noqa: BLE001
            procs = [self.me]
        cpu = ram = 0.0
        alive = {}
        for p in procs:
            q = self._procs.get(p.pid, p)
            try:
                c = q.cpu_percent(None)  # первый вызов для нового процесса даёт 0, дальше честно
                ram += q.memory_info().rss
                cpu += c
                alive[p.pid] = q
            except Exception:  # noqa: BLE001
                continue
        self._procs = alive
        return {"cpu": min(100.0, cpu / self.cores), "ram": ram / 2 ** 20, "sys_cpu": ps.cpu_percent(None)}


class Meter:
    def __init__(self, data_dir: Path, interval: float = 5.0, sampler: bool = True):
        self.dir = Path(data_dir) / "reports"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.interval = interval
        self.open: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._load: _Load | None = None
        self._last_save = 0.0
        self._stop = threading.Event()
        if sampler:
            threading.Thread(target=self._loop, name="hypecut-measure", daemon=True).start()

    # ---------- жизнь записи ----------
    def start(self, sid: str, kind: str, source: str, title: str = "") -> str:
        """Начало записи. Повторный вызов с тем же id ничего не делает."""
        with self._lock:
            if sid in self.open:
                return sid
            now = time.time()
            r = {
                "version": VERSION, "id": sid, "kind": kind, "source": source, "title": title,
                "status": "идёт", "started": _now_iso(now), "ended": None, "_t0": now,
                "media_seconds": 0.0, "processing_seconds": 0.0,
                "moments": [], "ai_calls": 0, "tokens_in": 0, "tokens_out": 0, "tokens_cache": 0, "ai_models": [],
                "_n": 0, "_cpu": 0.0, "_sys": 0.0, "_sys_n": 0, "_ram": 0.0, "_ram_n": 0,
                "cpu_peak_pct": None, "ram_peak_mb": None, "cpu_core_seconds": 0.0, "parallel_max": 1,
                "file": f"{datetime.fromtimestamp(now):%Y%m%d-%H%M%S}_{_safe(sid)}.json",
            }
            self.open[sid] = r
            self.parallel_check()
            self._write(r)
            log.info("Замер: начал отчёт %s (%s)", sid, kind)
            return sid

    def parallel_check(self) -> None:
        n = len(self.open)
        for r in self.open.values():
            r["parallel_max"] = max(r["parallel_max"], n)

    def media(self, sid: str | None, seconds: float) -> None:
        with self._lock:
            if sid in self.open:
                self.open[sid]["media_seconds"] += max(0.0, seconds)

    def set_media(self, sid: str | None, seconds: float) -> None:
        with self._lock:
            if sid in self.open:
                self.open[sid]["media_seconds"] = max(0.0, seconds)

    def work(self, sid: str | None, seconds: float) -> None:
        """Сколько секунд шла обработка (без ожидания хвоста клипа)."""
        with self._lock:
            if sid in self.open:
                self.open[sid]["processing_seconds"] += max(0.0, seconds)

    def moment(self, sid: str | None, clip_id: str, kind: str = "", score=None, reason: str = "",
               title: str = "", at: float | None = None) -> None:
        with self._lock:
            r = self.open.get(sid)
            if r is None:
                return
            r["moments"].append({"clip": clip_id, "kind": kind, "score": score, "reason": reason, "title": title,
                                 "at_minute": round(at / 60, 1) if at is not None else None, "good": None})
            self._write(r)

    def ai(self, usage, model: str | None = None, sid: str | None = None) -> None:
        """Токены одного вызова нейросети (usage из ответа Anthropic)."""
        sid = sid or CURRENT.get()
        with self._lock:
            r = self.open.get(sid)
            if r is None:
                return
            r["ai_calls"] += 1
            r["tokens_in"] += int(getattr(usage, "input_tokens", 0) or 0)
            r["tokens_out"] += int(getattr(usage, "output_tokens", 0) or 0)
            r["tokens_cache"] += int(getattr(usage, "cache_read_input_tokens", 0) or 0) + \
                int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
            if model and model not in r["ai_models"]:
                r["ai_models"].append(model)

    def finish(self, sid: str | None) -> dict | None:
        with self._lock:
            r = self.open.pop(sid, None)
            if r is None:
                return None
            r["status"] = "готово"
            r["ended"] = _now_iso()
            self._write(r)
            log.info("Замер: отчёт %s готов (%s)", sid, self.dir / r["file"])
            return self.public(r)

    def finish_all(self) -> None:
        for sid in list(self.open):
            self.finish(sid)

    # ---------- отметки «хороший / плохой» ----------
    def mark(self, clip_id: str, good: bool | None) -> bool:
        """Отметить момент. Ищет клип в идущих записях и в готовых отчётах."""
        with self._lock:
            for r in self.open.values():
                for m in r["moments"]:
                    if m["clip"] == clip_id:
                        m["good"] = good
                        self._write(r)
                        return True
            for f in sorted(self.dir.glob("*.json"), reverse=True):
                try:
                    r = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                for m in r.get("moments", []):
                    if m.get("clip") == clip_id:
                        m["good"] = good
                        g = sum(1 for x in r["moments"] if x.get("good") is True)
                        b = sum(1 for x in r["moments"] if x.get("good") is False)
                        r.update(good=g, bad=b, good_share=round(g / (g + b), 3) if g + b else None)
                        self._dump(f, r)
                        return True
        return False

    # ---------- отчёты ----------
    def reports(self) -> list[dict]:
        """Все отчёты: идущие (свежие цифры) и готовые, новые сверху."""
        with self._lock:
            live = {r["file"]: self.public(r) for r in self.open.values()}
        out = []
        for f in sorted(self.dir.glob("*.json"), reverse=True):
            if f.name in live:
                out.append(live.pop(f.name))
                continue
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return list(live.values()) + out

    def public(self, r: dict) -> dict:
        """Отчёт как он пишется в файл: без служебных полей, с посчитанными средними."""
        out = {k: v for k, v in r.items() if not k.startswith("_")}
        t0 = r["_t0"]
        auto = [m for m in r["moments"] if m.get("kind") != "user"]
        good = sum(1 for m in r["moments"] if m.get("good") is True)
        bad = sum(1 for m in r["moments"] if m.get("good") is False)
        out.update({
            "wall_minutes": round((time.time() - t0) / 60, 2) if r["status"] == "идёт" else
            round((datetime.fromisoformat(r["ended"]).timestamp() - t0) / 60, 2),
            "media_minutes": round(r["media_seconds"] / 60, 2),
            "processing_minutes": round(r["processing_seconds"] / 60, 2),
            "moments_found": len(auto),
            "user_clips": len(r["moments"]) - len(auto),
            "good": good, "bad": bad,
            "good_share": round(good / (good + bad), 3) if good + bad else None,
            "cpu_avg_pct": round(r["_cpu"] / r["_n"], 1) if r["_n"] else None,
            "cpu_peak_pct": round(r["cpu_peak_pct"], 1) if r["cpu_peak_pct"] is not None else None,
            "sys_cpu_avg_pct": round(r["_sys"] / r["_sys_n"], 1) if r["_sys_n"] else None,
            "ram_avg_mb": round(r["_ram"] / r["_ram_n"]) if r["_ram_n"] else None,
            "ram_peak_mb": round(r["ram_peak_mb"]) if r["ram_peak_mb"] is not None else None,
            "cpu_core_seconds": round(r["cpu_core_seconds"], 1),
            "samples": r["_n"],
            "ai_used": r["ai_calls"] > 0,
            "cpu_cores": os.cpu_count(),
            "ram_total_mb": self._load.ram_total_mb if self._load else None,
            "media_seconds": round(r["media_seconds"], 1), "processing_seconds": round(r["processing_seconds"], 1),
        })
        return out

    # ---------- внутреннее ----------
    def _write(self, r: dict) -> None:
        self._dump(self.dir / r["file"], self.public(r))

    @staticmethod
    def _dump(path: Path, data: dict) -> None:
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            log.warning("Замер: не удалось записать %s", path)

    def tick(self, s: dict, dt: float) -> None:
        """Один замер нагрузки: добавляется ко всем идущим записям.
        Работа процессора (ядро-секунды) делится поровну, если записей несколько одновременно."""
        with self._lock:
            n = len(self.open)
            for r in self.open.values():
                r["_n"] += 1
                r["_cpu"] += s["cpu"]
                r["cpu_peak_pct"] = max(r["cpu_peak_pct"] or 0.0, s["cpu"])
                r["cpu_core_seconds"] += s["cpu"] / 100 * (os.cpu_count() or 1) * dt / max(1, n)
                if s.get("sys_cpu") is not None:
                    r["_sys"] += s["sys_cpu"]
                    r["_sys_n"] += 1
                if s.get("ram") is not None:
                    r["_ram"] += s["ram"]
                    r["_ram_n"] += 1
                    r["ram_peak_mb"] = max(r["ram_peak_mb"] or 0.0, s["ram"])
            if n and time.time() - self._last_save > 60:  # идущие отчёты сохраняем раз в минуту: свет выключат, цифры останутся
                self._last_save = time.time()
                for r in self.open.values():
                    self._write(r)

    def _loop(self) -> None:
        _ensure_psutil()
        self._load = _Load()
        last = time.time()
        while not self._stop.wait(self.interval):
            try:
                s = self._load.sample()
                now = time.time()
                self.tick(s, now - last)
                last = now
            except Exception:  # noqa: BLE001
                log.exception("Замер нагрузки не удался")


# ---------- короткие вызовы для остального кода: ничего не делают, если замеры выключены ----------
def start(sid: str, kind: str, source: str, title: str = "") -> None:
    if METER:
        METER.start(sid, kind, source, title)


def media(sid, seconds: float) -> None:
    if METER:
        METER.media(sid, seconds)


def set_media(sid, seconds: float) -> None:
    if METER:
        METER.set_media(sid, seconds)


def work(sid, seconds: float) -> None:
    if METER:
        METER.work(sid, seconds)


def moment(sid, clip_id: str, **kw) -> None:
    if METER:
        METER.moment(sid, clip_id, **kw)


def ai(resp) -> None:
    if METER and resp is not None:
        METER.ai(getattr(resp, "usage", None), getattr(resp, "model", None))


def finish(sid) -> None:
    if METER:
        METER.finish(sid)


def mark(clip_id: str, good: bool | None) -> None:
    if METER:
        try:
            METER.mark(clip_id, good)
        except Exception:  # noqa: BLE001
            log.exception("Замер: отметка не сохранилась")
