"""Сводка замеров и примерная себестоимость часа обработки.

Собирает отчёты из data/reports/*.json (их пишет measure.py) в одну таблицу и считает:
  сервер: сколько ядер процессора уходит на час записи -> сколько это стоит на арендованном сервере;
  нейросеть: токены на час записи -> доллары;
  долю хороших клипов и цену одного хорошего клипа.

Запуск:  python -m hypecut_cloud.measure_report --data data
Цены можно поменять, например:  --server-usd-month 16 --server-cores 4 --ai-in 4 --ai-out 20
Только стандартная библиотека Python, ничего ставить не нужно.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

HOURS_IN_MONTH = 730


@dataclass
class Prices:
    server_usd_month: float = 16.0   # аренда сервера в месяц, $ (примерно Hetzner на 4 ядра и 8 ГБ)
    server_cores: int = 4            # сколько ядер у этого сервера
    target_load: float = 0.7         # насколько загружать сервер (0.7 = 70%, запас на всплески)
    cpu_factor: float = 1.0          # во сколько раз ядро сервера медленнее ядра твоего ПК (1.5 = на 50% медленнее)
    ai_in: float = 4.0               # нейросеть: $ за 1 млн входных токенов (Claude Opus 5.5)
    ai_out: float = 20.0             # нейросеть: $ за 1 млн выходных токенов (Claude Opus 5.5)
    usd_kzt: float = 520.0           # курс для тенге


def load_reports(folder: Path) -> list[dict]:
    out = []
    for f in sorted(Path(folder).glob("*.json")):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and "media_seconds" in r:
            out.append(r)
    return out


def _sum(rs, key) -> float:
    return sum(float(r.get(key) or 0) for r in rs)


def summarize(reports: list[dict], p: Prices | None = None) -> dict:
    p = p or Prices()
    hours = _sum(reports, "media_seconds") / 3600
    core_seconds = _sum(reports, "cpu_core_seconds") * p.cpu_factor
    tin, tout = _sum(reports, "tokens_in"), _sum(reports, "tokens_out")
    good, bad = int(_sum(reports, "good")), int(_sum(reports, "bad"))
    found = int(_sum(reports, "moments_found"))
    core_hour_usd = p.server_usd_month / HOURS_IN_MONTH / max(1, p.server_cores)
    cores_per_stream = (core_seconds / 3600) / hours if hours > 0 else None  # сколько ядер в среднем держит один поток
    server_h = cores_per_stream * core_hour_usd / max(0.05, p.target_load) if cores_per_stream is not None else None
    ai_total = (tin * p.ai_in + tout * p.ai_out) / 1e6
    ai_h = ai_total / hours if hours > 0 else None
    total_h = (server_h or 0) + (ai_h or 0) if hours > 0 else None
    cost_all = (total_h or 0) * hours
    ram_peaks = [float(r["ram_peak_mb"]) for r in reports if r.get("ram_peak_mb") is not None]
    cpu_avgs = [float(r["cpu_avg_pct"]) for r in reports if r.get("cpu_avg_pct") is not None]
    cpu_peaks = [float(r["cpu_peak_pct"]) for r in reports if r.get("cpu_peak_pct") is not None]

    def rnd(x, n=4):
        return None if x is None else round(x, n)

    return {
        "records": len(reports),
        "ai_records": sum(1 for r in reports if r.get("ai_used")),
        "media_hours": round(hours, 3),
        "processing_minutes": round(_sum(reports, "processing_minutes"), 1),
        "processing_min_per_hour": rnd(_sum(reports, "processing_minutes") / hours, 1) if hours > 0 else None,
        "moments_found": found,
        "moments_per_hour": rnd(found / hours, 1) if hours > 0 else None,
        "good": good, "bad": bad, "unmarked": max(0, int(_sum(reports, "moments_found") + _sum(reports, "user_clips")) - good - bad),
        "good_share": rnd(good / (good + bad), 3) if good + bad else None,
        "cpu_avg_pct": rnd(sum(cpu_avgs) / len(cpu_avgs), 1) if cpu_avgs else None,
        "cpu_peak_pct": rnd(max(cpu_peaks), 1) if cpu_peaks else None,
        "ram_peak_mb": round(max(ram_peaks)) if ram_peaks else None,
        "cores_per_stream": rnd(cores_per_stream, 3),
        "streams_per_server": rnd(p.server_cores * p.target_load / cores_per_stream, 1) if cores_per_stream else None,
        "tokens_in": int(tin), "tokens_out": int(tout),
        "tokens_per_hour": round((tin + tout) / hours) if hours > 0 else None,
        "server_usd_per_hour": rnd(server_h),
        "ai_usd_per_hour": rnd(ai_h),
        "total_usd_per_hour": rnd(total_h),
        "total_kzt_per_hour": rnd(total_h * p.usd_kzt, 1) if total_h is not None else None,
        "usd_per_good_clip": rnd(cost_all / good) if good else None,
        "prices": asdict(p),
    }


COLUMNS = [  # (поле отчёта, заголовок в таблице)
    ("started", "Начало"), ("kind", "Тип"), ("source", "Канал / источник"), ("status", "Статус"),
    ("media_minutes", "Запись, мин"), ("processing_minutes", "Обработка, мин"), ("wall_minutes", "Всего, мин"),
    ("moments_found", "Моментов найдено"), ("user_clips", "Клипов кнопкой"), ("good", "Хороших"), ("bad", "Плохих"),
    ("good_share", "Доля хороших"), ("cpu_avg_pct", "Процессор средн., %"), ("cpu_peak_pct", "Процессор пик, %"),
    ("sys_cpu_avg_pct", "Весь ПК средн., %"), ("ram_avg_mb", "Память средн., МБ"), ("ram_peak_mb", "Память пик, МБ"),
    ("cpu_core_seconds", "Ядро-секунд"), ("parallel_max", "Записей одновременно"), ("ai_used", "Нейросеть"),
    ("ai_calls", "Вызовов ИИ"), ("tokens_in", "Токенов вход"), ("tokens_out", "Токенов выход"), ("cpu_cores", "Ядер в ПК"),
    ("file", "Файл отчёта"),
]


def _cell(v):
    """Для Excel на русском: дробь через запятую, да/нет вместо True/False."""
    if v is True:
        return "да"
    if v is False:
        return "нет"
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")
    return v


def write_csv(path: Path, reports: list[dict], s: dict) -> Path:
    """Таблица для Excel: строка на каждую запись, внизу итог и цена часа. Разделитель «;», кодировка UTF-8 с BOM."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([h for _, h in COLUMNS])
        for r in sorted(reports, key=lambda r: r.get("started") or ""):
            w.writerow([_cell(r.get(k)) for k, _ in COLUMNS])
        w.writerow([])
        for label, key in SUMMARY_LINES:
            w.writerow([label, _cell(s.get(key))])
        w.writerow([])
        w.writerow(["Цены для расчёта"])
        for fld in fields(Prices):
            w.writerow([PRICE_LABELS[fld.name], _cell(s["prices"][fld.name])])
    return path


SUMMARY_LINES = [
    ("Записей", "records"), ("Из них с нейросетью", "ai_records"), ("Часов записи", "media_hours"),
    ("Минут обработки на час записи", "processing_min_per_hour"), ("Моментов найдено", "moments_found"),
    ("Моментов на час", "moments_per_hour"), ("Хороших", "good"), ("Плохих", "bad"), ("Без отметки", "unmarked"),
    ("Доля хороших", "good_share"), ("Процессор средн., %", "cpu_avg_pct"), ("Процессор пик, %", "cpu_peak_pct"),
    ("Память пик, МБ", "ram_peak_mb"), ("Ядер на один поток", "cores_per_stream"),
    ("Потоков на один сервер", "streams_per_server"), ("Токенов на час", "tokens_per_hour"),
    ("Сервер, $ за час", "server_usd_per_hour"), ("Нейросеть, $ за час", "ai_usd_per_hour"),
    ("ИТОГО, $ за час", "total_usd_per_hour"), ("ИТОГО, ₸ за час", "total_kzt_per_hour"),
    ("$ за один хороший клип", "usd_per_good_clip"),
]
PRICE_LABELS = {
    "server_usd_month": "Сервер, $ в месяц", "server_cores": "Ядер у сервера", "target_load": "Загрузка сервера",
    "cpu_factor": "Ядро сервера медленнее ПК, раз", "ai_in": "ИИ: $ за 1 млн входных токенов",
    "ai_out": "ИИ: $ за 1 млн выходных токенов", "usd_kzt": "Курс, ₸ за $",
}


def text(s: dict) -> str:
    def f(v, unit=""):
        return "нет данных" if v is None else f"{v}{unit}"
    lines = ["", "ИТОГ ЗАМЕРОВ HypeCut", "=" * 40,
             f"Записей: {s['records']} (с нейросетью: {s['ai_records']}), часов записи: {s['media_hours']}"]
    if not s["records"]:
        lines.append("Отчётов пока нет. Запусти HypeCut, дай ему обработать эфир или видео и запусти сводку снова.")
        return "\n".join(lines)
    lines += [
        f"Обработка: {f(s['processing_min_per_hour'], ' мин')} на 1 час записи",
        f"Моменты: {s['moments_found']} ({f(s['moments_per_hour'])} в час). "
        f"Хороших {s['good']}, плохих {s['bad']}, без отметки {s['unmarked']}. "
        f"Доля хороших: {f(None if s['good_share'] is None else round(s['good_share'] * 100), '%')}",
        f"Процессор: в среднем {f(s['cpu_avg_pct'], '%')}, пик {f(s['cpu_peak_pct'], '%')}. "
        f"Память пик: {f(s['ram_peak_mb'], ' МБ')}",
        f"Один поток держит {f(s['cores_per_stream'])} ядра. Сервер на {s['prices']['server_cores']} ядра "
        f"потянет примерно {f(s['streams_per_server'])} потоков одновременно",
        f"Токенов нейросети на час: {f(s['tokens_per_hour'])}",
        "",
        f"СЕБЕСТОИМОСТЬ ЧАСА: ${f(s['total_usd_per_hour'])} (≈ {f(s['total_kzt_per_hour'], ' ₸')})",
        f"  сервер ${f(s['server_usd_per_hour'])} + нейросеть ${f(s['ai_usd_per_hour'])}",
        f"Один хороший клип стоит: ${f(s['usd_per_good_clip'])}",
        "",
        "Это примерная цифра: интернет и диск не учтены, а процессор сервера может быть медленнее твоего ПК "
        "(параметр --cpu-factor).",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Сводка замеров HypeCut и себестоимость часа обработки")
    ap.add_argument("--data", default="data", help="папка data HypeCut (внутри неё reports/)")
    ap.add_argument("--out", default=None, help="куда сохранить таблицу (по умолчанию data/svodka-zamerov.csv)")
    for fld in fields(Prices):
        ap.add_argument("--" + fld.name.replace("_", "-"), type=type(fld.default), default=fld.default,
                        help=PRICE_LABELS[fld.name])
    a = ap.parse_args(argv)
    data = Path(a.data)
    folder = data / "reports" if (data / "reports").is_dir() else data
    prices = Prices(**{fld.name: getattr(a, fld.name) for fld in fields(Prices)})
    reports = load_reports(folder)
    s = summarize(reports, prices)
    out = Path(a.out) if a.out else data / "svodka-zamerov.csv"
    try:
        write_csv(out, reports, s)
    except OSError as e:
        print(f"Не получилось сохранить таблицу {out}: {e}")
        out = None
    print(text(s))
    if out:
        print(f"\nТаблица для Excel: {out.resolve()}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
