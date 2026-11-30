"""BUG-006: субтитры. Честный статус распознавания, повтор для старых клипов, язык, правка слов и экспорт
с субтитрами во всех форматах (9:16, 16:9, 1:1). Настоящий Whisper тут не нужен: speech.transcribe подменяется."""
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hypecut_cloud import enhance, speech
from hypecut_cloud.api import create_app
from hypecut_cloud.auth import issue_session
from hypecut_cloud.config import Config
from hypecut_cloud.db import DB

SECRET = "test-secret-0123456789abcdef0123456789"
WORDS = [speech.Word(0.5, 0.9, "Привет"), speech.Word(0.9, 1.3, "всем"), speech.Word(1.3, 1.8, "сегодня"),
         speech.Word(2.6, 3.0, "Сәлем"), speech.Word(3.0, 3.5, "Қазақстан")]


def make_video(path: Path, seconds: int = 4, audio: bool = True) -> Path:
    args = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=25:d={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=300:d={seconds}", "-c:a", "aac"]
    subprocess.run(args + ["-c:v", "libx264", "-preset", "ultrafast", "-shortest", str(path)], check=True)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    cfg = Config(data_dir=tmp_path, jwt_secret=SECRET, dev_login=True)
    cfg.clips_dir.mkdir(parents=True)
    db = DB(":memory:")
    u = db.upsert_user("dev", "viewer")
    db.set_plan(u["id"], "pro", time.time() + 86400)
    make_video(cfg.clips_dir / "old.mp4")
    # старый клип v0.7: распознавание тогда молча падало, слов нет, статуса нет
    db.add_clip(id="old", channel="twitch:streamer", stream_id="s", file="old.mp4", reason="звук", kind="audio",
                created=time.time(), duration=4.0, moment=1.0, messages="[]", title="Тест", words="[]", height=360)
    db.add_delivery("old", u["id"], "s", sent=True)
    client = TestClient(create_app(cfg, db))
    return cfg, db, client, {"Authorization": f"Bearer {issue_session(u['id'], SECRET)}"}


def wait_done(client, h, cid="old"):
    for _ in range(100):
        r = client.get(f"/clips/{cid}/subtitles", headers=h).json()
        if r["sub_status"] != "working":
            return r
        time.sleep(0.05)
    raise AssertionError("распознавание не закончилось")


def test_old_clip_without_words_says_none_and_can_regenerate(env, monkeypatch):
    cfg, db, client, h = env
    seen = {}

    def fake(video, language=None, ss=0.0, t=None, on_stage=None):
        seen["lang"] = language
        on_stage and on_stage("speech")
        return speech.Result("ready", WORDS, language or "ru")

    monkeypatch.setattr(speech, "transcribe", fake)
    clip = client.get("/clips", headers=h).json()[0]
    assert clip["sub_status"] == "none" and clip["words"] == []  # не «готово», а честно «нет»
    r = client.post("/clips/old/subtitles", json={"language": "kk"}, headers=h).json()
    assert r["sub_status"] in ("working", "ready")
    r = wait_done(client, h)
    assert r["sub_status"] == "ready" and r["sub_lang"] == "kk" and len(r["words"]) == 5
    assert seen["lang"] == "kk"
    assert db.clip("old")["transcript"].startswith("Привет")
    assert client.get("/clips", headers=h).json()[0]["sub_status"] == "ready"


@pytest.mark.parametrize("status,error,shown", [
    ("no_speech", None, "В этом клипе нет речи"),
    ("error", "Модель распознавания не загрузилась: нет сети", "Модель распознавания не загрузилась: нет сети"),
    ("unavailable", None, "Распознавание речи не установлено"),
    ("off", None, "HYPECUT_SUBTITLES=0"),
])
def test_failures_are_reported_not_swallowed(env, monkeypatch, status, error, shown):
    cfg, db, client, h = env
    monkeypatch.setattr(speech, "transcribe", lambda *a, **k: speech.Result(status, error=error))
    client.post("/clips/old/subtitles", json={"language": "auto"}, headers=h)
    r = wait_done(client, h)
    assert r["sub_status"] == status and shown in r["sub_error"]


def test_bad_language_rejected(env):
    _, _, client, h = env
    assert client.post("/clips/old/subtitles", json={"language": "de"}, headers=h).status_code == 400


def test_pyav_free_audio_and_no_speech(tmp_path):
    """Звук достаём через ffmpeg (не через PyAV, из-за которого всё ломалось); видео без звука — «нет речи»."""
    a = speech.load_audio(make_video(tmp_path / "a.mp4"))
    assert a.dtype.name == "float32" and 3.5 * speech.SR < a.size < 4.5 * speech.SR
    assert speech.load_audio(make_video(tmp_path / "n.mp4", audio=False)).size == 0


def test_hallucinations_filtered():
    assert speech.is_hallucination("Продолжение следует...")
    assert speech.is_hallucination("Субтитры сделал DimaTorzok")
    assert not speech.is_hallucination("Продолжаем играть")


def test_language_pick_prefers_ru_en_kk():
    class M:
        def __init__(self, top, probs):
            self.r = (top, dict(probs)[top], probs)

        def detect_language(self, audio=None, vad_filter=False):
            return self.r
    assert speech.pick_language(M("uk", [("uk", 0.6), ("ru", 0.3)]), None) == "ru"
    assert speech.pick_language(M("tt", [("tt", 0.5), ("kk", 0.2), ("ru", 0.1)]), None) == "kk"
    assert speech.pick_language(M("de", [("de", 0.95), ("en", 0.01)]), None) == "de"
    assert speech.pick_language(M("en", [("en", 0.9)]), None) == "en"


def test_ass_position_size_highlight_and_kazakh_font(tmp_path):
    ass = enhance.write_ass(WORDS, tmp_path / "s.ass", 1280, 720, x=640, y=200, size=1.5, upper=False,
                            highlight=False, font="russo")
    text = ass.read_text(encoding="utf-8")
    assert "\\pos(640,200)" in text and "Сәлем Қазақстан" in text  # без подсветки — фраза целиком, без заглавных
    assert "Exo 2 Black" in text  # в Russo One нет казахских букв
    assert enhance.caption_size(1080, 1920) == enhance.caption_size(1080, 1080 * 16 // 9)


@pytest.mark.parametrize("body,size", [
    ({"vertical": True}, (360, 640)),
    ({"vertical": False, "aspect": "16:9"}, (640, 360)),
    ({"vertical": False, "aspect": "1:1"}, (360, 360)),
])
def test_export_burns_edited_captions_in_every_format(env, body, size, monkeypatch):
    """Экспорт с исправленными словами: субтитры впекаются и в 9:16, и в 16:9, и в 1:1."""
    cfg, db, client, h = env
    burned = []
    real = enhance.write_ass

    def spy(words, out, width=1080, height=1920, **kw):
        burned.append((width, height, [w.text for w in words], kw))
        return real(words, out, width, height, **kw)

    monkeypatch.setattr(enhance, "write_ass", spy)
    words = [[0.5, 1.0, "Свой"], [1.0, 1.5, "текст"]]
    r = client.post("/clips/old/edit", headers=h, json={**body, "start": 0, "end": 4, "subtitles": True, "title": "",
                                                       "words": words, "caption_y": 0.3, "caption_size": 1.2})
    assert r.status_code == 200, r.text
    assert burned and burned[0][2] == ["Свой", "текст"] and burned[0][3]["y"] == int(burned[0][1] * 0.3)
    out = next(cfg.clips_dir.glob("old.vE*.mp4"))
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert tuple(int(x) for x in wh.split(",")) == size
