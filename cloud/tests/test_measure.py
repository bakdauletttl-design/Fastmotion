"""Замеры себестоимости: отчёт на каждую запись, отметки хороший/плохой, сводка и цена часа."""
import asyncio
import json
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from hypecut.detector import Trigger
from hypecut_cloud import enhance, measure
from hypecut_cloud.api import create_app
from hypecut_cloud.config import Config
from hypecut_cloud.db import DB
from hypecut_cloud.measure_report import Prices, load_reports, main as report_main, summarize
from hypecut_cloud.pipeline.engine import Engine
from hypecut_cloud.worker import ChannelWorker, Dispatcher, Manager
from test_cloud import FakeRecorder, _make_segments
from test_pipeline import PODCAST, speech

SECRET = "test-secret-0123456789abcdef0123456789"
USAGE = SimpleNamespace(input_tokens=1000, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0)


@pytest.fixture
def meter(tmp_path):
    m = measure.setup(tmp_path, interval=3600)  # фоновые замеры не мешают: нагрузку подаём руками через tick
    yield m
    measure.METER = None


def test_report_fields_marks_and_finish(meter, tmp_path):
    meter.start("s1", "live", "twitch:aru", "aru")
    meter.start("s1", "live", "twitch:aru")  # повторный старт ничего не ломает
    meter.media("s1", 1800)
    meter.work("s1", 90)
    meter.tick({"cpu": 20.0, "ram": 300.0, "sys_cpu": 35.0}, 10)
    meter.tick({"cpu": 60.0, "ram": 500.0, "sys_cpu": 70.0}, 10)
    meter.moment("s1", "c1", kind="chat", score=5, reason="чат x5", at=125)
    meter.moment("s1", "c2", kind="audio", score=8)
    meter.moment("s1", "u1", kind="user")
    meter.ai(USAGE, "claude-opus-5-5", sid="s1")
    assert meter.mark("c1", True) and meter.mark("c2", False) and not meter.mark("nope", True)

    r = meter.finish("s1")
    assert r["status"] == "готово" and r["media_minutes"] == 30 and r["processing_minutes"] == 1.5
    assert r["moments_found"] == 2 and r["user_clips"] == 1 and r["good"] == 1 and r["bad"] == 1 and r["good_share"] == 0.5
    assert r["cpu_avg_pct"] == 40 and r["cpu_peak_pct"] == 60 and r["ram_avg_mb"] == 400 and r["ram_peak_mb"] == 500
    assert r["sys_cpu_avg_pct"] == 52.5 and r["ai_used"] and r["tokens_in"] == 1000 and r["tokens_out"] == 50
    assert r["moments"][0]["at_minute"] == 2.1
    files = list((tmp_path / "reports").glob("*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text(encoding="utf-8"))["status"] == "готово"

    # отметка после конца записи меняет готовый файл и пересчитывает долю
    assert meter.mark("c2", True)
    saved = load_reports(tmp_path / "reports")[0]
    assert saved["good"] == 2 and saved["bad"] == 0 and saved["good_share"] == 1.0
    assert meter.finish("s1") is None


def test_parallel_records_split_cpu_work(meter):
    meter.start("a", "live", "twitch:a")
    meter.start("b", "url", "youtube")
    meter.tick({"cpu": 50.0, "ram": None, "sys_cpu": None}, 10)
    a = meter.public(meter.open["a"])
    # 50% процессора 10 секунд делится на две записи
    assert a["parallel_max"] == 2 and a["cpu_core_seconds"] == pytest.approx(0.5 * (measure.os.cpu_count() or 1) * 10 / 2, 0.01)
    assert a["ram_peak_mb"] is None


def test_summary_and_cost_per_hour(tmp_path):
    reports = [
        {"media_seconds": 7200, "cpu_core_seconds": 3600, "tokens_in": 1_000_000, "tokens_out": 100_000,
         "good": 6, "bad": 2, "moments_found": 10, "user_clips": 0, "processing_minutes": 30, "ai_used": True,
         "cpu_avg_pct": 30, "cpu_peak_pct": 80, "ram_peak_mb": 700},
        {"media_seconds": 3600, "cpu_core_seconds": 1800, "tokens_in": 0, "tokens_out": 0,
         "good": 2, "bad": 0, "moments_found": 5, "user_clips": 1, "processing_minutes": 15, "ai_used": False},
    ]
    p = Prices(server_usd_month=73, server_cores=4, target_load=0.5, ai_in=4, ai_out=20)
    s = summarize(reports, p)
    assert s["media_hours"] == 3 and s["cores_per_stream"] == 0.5  # 1.5 ядро-часа на 3 часа записи
    assert s["server_usd_per_hour"] == pytest.approx(0.5 * 73 / 730 / 4 / 0.5, abs=1e-4)  # $0.025
    assert s["ai_usd_per_hour"] == pytest.approx((4 + 2) / 3, abs=1e-4)  # $4 вход + $2 выход за 3 часа
    assert s["total_usd_per_hour"] == pytest.approx(0.025 + 2, abs=1e-3)
    assert s["good_share"] == 0.8 and s["unmarked"] == 6 and s["streams_per_server"] == 4
    assert s["usd_per_good_clip"] == pytest.approx(2.025 * 3 / 8, abs=1e-3)
    assert s["processing_min_per_hour"] == 15 and s["ram_peak_mb"] == 700
    assert summarize([])["total_usd_per_hour"] is None


def test_report_script_writes_excel_table(meter, tmp_path, capsys):
    meter.start("s1", "upload", "file", "Подкаст")
    meter.media("s1", 600)
    meter.tick({"cpu": 25.0, "ram": 200.0, "sys_cpu": 30.0}, 60)
    meter.finish("s1")
    assert report_main(["--data", str(tmp_path), "--server-usd-month", "10", "--server-cores", "2"]) == 0
    out = capsys.readouterr().out
    assert "СЕБЕСТОИМОСТЬ ЧАСА" in out
    table = (tmp_path / "svodka-zamerov.csv").read_text(encoding="utf-8-sig")
    assert table.startswith("Начало;Тип;") and "Подкаст" not in table.splitlines()[0] and "ИТОГО, $ за час" in table
    assert "Сервер, $ в месяц;10" in table


def test_live_stream_report(meter, tmp_path, monkeypatch):
    """Эфир: куски записи, клип с вызовом нейросети в потоке, конец эфира закрывает отчёт."""
    cfg = Config(data_dir=tmp_path, jwt_secret=SECRET, dev_login=True)
    cfg.clips_dir.mkdir(parents=True)
    cfg.pre_roll, cfg.post_roll, cfg.segment_seconds = 6, 0, 0
    db = DB(":memory:")
    segs = _make_segments(tmp_path)

    def title(*a):  # как ai_title: ответ нейросети приходит в другом потоке
        measure.ai(SimpleNamespace(usage=USAGE, model="claude-opus-5-5"))
        return "Заголовок"
    monkeypatch.setattr(enhance, "make_title", title)
    disp = Dispatcher(cfg, db, None)
    w = ChannelWorker(cfg, db, disp, "twitch:aru", recorder=FakeRecorder(segs))

    async def run():
        for s in segs:
            await w._on_segment(s)
        return await w.make_clip(Trigger(at=segs[-1].end, reason="чат x5", score=5, kind="chat"))
    clip_id = asyncio.run(run())
    assert clip_id
    r = meter.public(meter.open[w.stream_id])
    assert r["kind"] == "live" and r["source"] == "twitch:aru" and r["media_minutes"] == 0.2
    assert r["moments_found"] == 1 and r["moments"][0]["clip"] == clip_id and r["tokens_in"] == 1000
    assert r["processing_seconds"] > 0

    m = Manager(cfg, db, disp)
    m.workers["twitch:aru"] = w
    m.measure_tick()
    assert w.stream_id in meter.open  # эфир ещё идёт
    w.recorder.live = False
    m.measure_tick()
    assert not meter.open and load_reports(tmp_path / "reports")[0]["status"] == "готово"


def test_upload_report(meter, tmp_path):
    cfg = Config(data_dir=tmp_path, jwt_secret=SECRET, dev_login=True, public_url="http://x")
    cfg.clips_dir.mkdir(parents=True)
    db = DB(":memory:")
    client = TestClient(create_app(cfg, db))
    h = {"Authorization": "Bearer " + client.post("/auth/dev", json={"name": "a"}).json()["token"]}
    words, turns, end = speech(PODCAST, gap=1.0)
    video = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x180:d={end + 2:.0f}:r=15",
                    "-f", "lavfi", "-i", f"sine=frequency=300:d={end + 2:.0f}", "-shortest", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(video)], check=True)
    up = client.post("/uploads?kind=source", content=video.read_bytes(), headers=h).json()["id"]
    sid = client.post("/sources", json={"kind": "upload", "upload": up, "scenario": "podcast", "title": "Подкаст"},
                      headers=h).json()["id"]

    def review(hs, sc, title):
        measure.ai(SimpleNamespace(usage=USAGE, model="claude-opus-5-5"))
        return hs
    eng = Engine(db, cfg.clips_dir, upload_path=lambda uid, upid: cfg.clips_dir / "uploads" / f"u{uid}_{upid}.mp4",
                 transcribe=lambda path: words, diarizer=lambda path: turns, review=review)
    eng.run(sid)
    r = load_reports(tmp_path / "reports")[0]
    assert r["kind"] == "upload" and r["title"] == "Подкаст" and r["status"] == "готово"
    assert r["media_seconds"] > 20 and r["processing_seconds"] > 0 and r["moments_found"] >= 1 and r["ai_calls"] == 1

    # «Принять» в приложении = хороший клип, «Отклонить» = плохой
    clip = r["moments"][0]["clip"]
    assert client.post(f"/clips/{clip}/review", json={"status": "rejected"}, headers=h).json()["ok"]
    assert load_reports(tmp_path / "reports")[0]["bad"] == 1

    # страница замеров
    assert "Замеры обработки" in client.get("/measure").text
    d = client.get("/measure/data?server_usd_month=20").json()
    assert d["reports"][0]["id"] == sid and d["summary"]["prices"]["server_usd_month"] == 20
    assert client.post("/measure/mark", json={"clip": clip, "good": True}).json()["ok"]
    assert client.get("/measure/data").json()["summary"]["good"] == 1
    assert client.post("/measure/mark", json={"clip": "nope", "good": True}).status_code == 404
    csv_text = client.get("/measure/svodka.csv").content.decode("utf-8-sig")
    assert "Подкаст" in csv_text or "file" in csv_text


def test_page_closed_on_real_server(meter, tmp_path):
    cfg = Config(data_dir=tmp_path, jwt_secret=SECRET, dev_login=False, admin_token="adm")
    client = TestClient(create_app(cfg, DB(":memory:")))
    assert client.get("/measure").status_code == 401
    assert client.get("/measure?token=adm").status_code == 200


def test_off_when_not_enabled(tmp_path, monkeypatch):
    monkeypatch.delenv("HYPECUT_MEASURE", raising=False)
    monkeypatch.delenv("DEV_LOGIN", raising=False)
    assert not measure.enabled()
    monkeypatch.setenv("DEV_LOGIN", "1")
    assert measure.enabled()
    measure.METER = None
    measure.start("x", "live", "y")  # выключено: просто ничего не делает
    measure.mark("x", True)
    client = TestClient(create_app(Config(data_dir=tmp_path, jwt_secret=SECRET, dev_login=True), DB(":memory:")))
    assert client.get("/measure").status_code == 404
