"""Распознавание речи для субтитров: аудио из клипа -> Whisper -> слова с таймингом.

Почему отдельный модуль. Раньше faster-whisper сам читал звук из видео через библиотеку PyAV.
В PyAV 19 (сентябрь 2026) убрали аргумент, который faster-whisper 1.2.1 передаёт при открытии файла,
и каждое распознавание падало с TypeError. Ошибку ловил общий except, клип сохранялся с пустым
списком слов, а в редакторе субтитры «включались», но текста не было. Теперь звук достаём сами
через ffmpeg (он и так есть), а результат всегда несёт понятный статус, а не просто пустой список.

Статусы (поле clips.sub_status):
  ready        слова есть
  no_speech    речи в клипе нет (тишина, только игра или музыка)
  off          субтитры выключены настройкой HYPECUT_SUBTITLES=0
  unavailable  faster-whisper не установлен
  error        что-то сломалось: текст ошибки в sub_error
  working      идёт распознавание прямо сейчас (ставит api, не этот модуль)
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from hypecut.paths import FFMPEG

log = logging.getLogger(__name__)

SR = 16000
LANGS = ("ru", "en", "kk")  # языки, которые выбирает человек; «auto» определяет сам
# языки, которые Whisper путает с русским и казахским на коротких кусках: их заменяем на ближайший из LANGS
NEAR = {"uk", "be", "tt", "ba", "ky", "uz", "tk", "mn", "bg", "sr", "mk"}

# фразы, которые Whisper «слышит» в тишине и музыке (выучил их из титров видео)
HALLUCINATIONS = (
    "продолжение следует", "субтитры сделал", "субтитры создавал", "субтитры подготовил", "редактор субтитров",
    "корректор", "dimatorzok", "димаорзок", "спасибо за просмотр", "подписывайтесь на канал", "ставьте лайк",
    "thank you for watching", "thanks for watching", "please subscribe", "amara.org", "subtitles by",
    "қарағаныңызға рахмет",
)

MESSAGES = {
    "ready": "Субтитры готовы",
    "no_speech": "В этом клипе нет речи",
    "off": "Субтитры выключены в настройках (HYPECUT_SUBTITLES=0)",
    "unavailable": "Распознавание речи не установлено на сервере (нет faster-whisper)",
}


@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Result:
    status: str
    words: list[Word] = field(default_factory=list)
    language: str | None = None
    error: str | None = None
    seconds: float = 0.0  # сколько шло распознавание

    @property
    def message(self) -> str:
        return self.error or MESSAGES.get(self.status, self.status)


def enabled() -> bool:
    return os.environ.get("HYPECUT_SUBTITLES", "1").strip() != "0"


def model_name() -> str:
    return (os.environ.get("WHISPER_MODEL") or "base").strip()


def models_dir() -> Path:
    return Path(os.environ.get("HYPECUT_DATA", "data")) / "models"


def installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 — сломанная установка тоже «не установлено»
        return False


# ---------- модель ----------
_model = None
_model_error: tuple[float, str] | None = None  # когда и почему модель не загрузилась
_load_lock = threading.Lock()
_run_lock = threading.Lock()  # распознаём по одному клипу: на домашнем ПК два сразу только мешают
RETRY_AFTER = 120.0


def _local_model(name: str) -> Path | None:
    """Модель, которая уже лежит на диске: WHISPER_MODEL_DIR или data/models/whisper-<имя>."""
    for p in (os.environ.get("WHISPER_MODEL_DIR"), models_dir() / f"whisper-{name}", name):
        if p and (Path(p) / "model.bin").exists():
            return Path(p)
    return None


def _download(name: str) -> Path:
    """Качает модель с Hugging Face; если сайт недоступен (DNS, блокировка), пробует зеркало."""
    from faster_whisper.utils import _MODELS  # имя -> репозиторий Systran/faster-whisper-<имя>
    from huggingface_hub import snapshot_download
    repo = _MODELS.get(name, name)
    target = models_dir() / f"whisper-{name}"
    patterns = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
    errors = []
    for endpoint in [os.environ.get("HF_ENDPOINT") or "https://huggingface.co", "https://hf-mirror.com"]:
        try:
            log.info("Качаю модель распознавания речи %s с %s…", repo, endpoint)
            snapshot_download(repo, local_dir=str(target), allow_patterns=patterns, endpoint=endpoint)
            if (target / "model.bin").exists():
                return target
        except Exception as e:  # noqa: BLE001
            errors.append(f"{endpoint}: {type(e).__name__}: {str(e)[:160]}")
    raise RuntimeError("Не получилось скачать модель распознавания речи (" + "; ".join(errors) + ")")


def model():
    """Загруженная модель Whisper. ImportError: faster-whisper не установлен. RuntimeError: модель не загрузилась."""
    global _model, _model_error
    if _model is not None:
        return _model
    with _load_lock:
        if _model is not None:
            return _model
        if _model_error and time.time() - _model_error[0] < RETRY_AFTER:
            raise RuntimeError(_model_error[1])
        from faster_whisper import WhisperModel
        name = model_name()
        try:
            path = _local_model(name) or _download(name)
            _model = WhisperModel(str(path), device="cpu", compute_type="int8",
                                  cpu_threads=int(os.environ.get("WHISPER_THREADS", "2")))
            _model_error = None
            log.info("Модель распознавания речи готова: %s", path)
            return _model
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, RuntimeError) else f"Модель распознавания не загрузилась: {type(e).__name__}: {e}"
            _model_error = (time.time(), msg[:400])
            raise RuntimeError(_model_error[1]) from e


def status() -> dict:
    """Для /diag и редактора: готово ли распознавание речи на этом сервере."""
    out = {"enabled": enabled(), "installed": installed(), "model": model_name(), "loaded": _model is not None,
           "local_model": str(_local_model(model_name()) or "") or None, "error": None, "langs": list(LANGS)}
    if _model_error and _model is None:
        out["error"] = _model_error[1]
    return out


# ---------- звук ----------
def load_audio(video: Path, ss: float = 0.0, t: float | None = None):
    """Звук клипа: 16 кГц, моно, float32. Тихую речь поднимаем, низкий гул срезаем."""
    import numpy as np
    cut = (["-ss", f"{ss:.2f}"] if ss else []) + (["-t", f"{t:.2f}"] if t else [])
    p = subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", *cut, "-i", str(video), "-vn",
                        "-ac", "1", "-ar", str(SR), "-af", "highpass=f=70,dynaudnorm=f=200:g=15:p=0.9:m=20",
                        "-f", "f32le", "-"], capture_output=True, timeout=600)
    if p.returncode != 0:
        err = p.stderr.decode(errors="replace").strip()[-300:]
        if "does not contain any stream" in err or "Output file #0 does not contain" in err or "matches no streams" in err:
            return np.zeros(0, dtype=np.float32)
        raise RuntimeError(f"ffmpeg не смог достать звук: {err or p.returncode}")
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def _norm(text: str) -> str:
    return re.sub(r"[^\w ]+", "", text.lower()).strip()


def is_hallucination(text: str) -> bool:
    n = _norm(text)
    return not n or any(h in n for h in HALLUCINATIONS)


def pick_language(m, audio) -> str | None:
    """Язык речи. Русский, английский и казахский в приоритете: на коротких клипах Whisper
    иногда называет похожий язык (украинский, татарский…), тогда берём ближайший из трёх."""
    try:
        lang, prob, probs = m.detect_language(audio=audio, vad_filter=True)
    except Exception:  # noqa: BLE001 — старый faster-whisper без detect_language: пусть Whisper решит сам
        return None
    if lang in LANGS:
        return lang
    best = max(((p, code) for code, p in probs if code in LANGS), default=(0.0, None))
    if best[1] and (lang in NEAR or best[0] >= prob * 0.15):
        return best[1]
    return lang


def transcribe(video: Path, language: str | None = None, ss: float = 0.0, t: float | None = None,
               on_stage=None) -> Result:
    """Речь в клипе с таймингом каждого слова. language: ru | en | kk | None (определить самому).
    on_stage(имя): model (загружаю модель) | audio (достаю звук) | queue (жду очереди) | speech (распознаю речь) | words (собираю субтитры)."""
    t0 = time.time()
    stage = on_stage or (lambda _name: None)
    if not enabled():
        return Result("off")
    try:
        if _model is None:
            stage("model")
        m = model()
    except ImportError:
        return Result("unavailable")
    except Exception as e:  # noqa: BLE001
        log.warning("Распознавание речи недоступно: %s", e)
        return Result("error", error=str(e))
    try:
        stage("audio")
        audio = load_audio(video, ss, t)
    except Exception as e:  # noqa: BLE001
        log.warning("Нет звука из %s: %s", video.name, e)
        return Result("error", error=str(e)[:400])
    import numpy as np
    if audio.size < SR * 0.3 or float(np.abs(audio).max(initial=0.0)) < 0.003:
        return Result("no_speech", seconds=time.time() - t0)
    lang = language if language in LANGS else None
    try:
        stage("queue")  # ждём, пока распознается другой клип: по одному за раз
        with _run_lock:
            stage("speech")
            lang = lang or pick_language(m, audio)
            segments, info = m.transcribe(
                audio, language=lang, word_timestamps=True, vad_filter=True,
                vad_parameters={"threshold": 0.35, "min_silence_duration_ms": 600, "speech_pad_ms": 250},
                beam_size=int(os.environ.get("WHISPER_BEAM", "3")), condition_on_previous_text=False,
                no_speech_threshold=0.6, compression_ratio_threshold=2.4, temperature=[0.0, 0.2, 0.4])
            words: list[Word] = []
            for s in segments:  # segments — генератор: распознавание идёт по мере чтения
                if is_hallucination(s.text) or (s.no_speech_prob > 0.75 and s.avg_logprob < -0.9):
                    continue
                for w in s.words or []:
                    text = w.word.strip()
                    if text and w.end > w.start - 0.01:
                        words.append(Word(round(float(w.start), 2), round(float(max(w.end, w.start + 0.05)), 2), text[:40]))
            lang = lang or getattr(info, "language", None)
            stage("words")  # речь распознана, дальше только собрать субтитры и сохранить
    except Exception as e:  # noqa: BLE001
        log.exception("Не получилось распознать речь в %s", video.name)
        return Result("error", language=lang, error=f"Ошибка распознавания: {type(e).__name__}: {str(e)[:300]}",
                      seconds=time.time() - t0)
    if not words:
        return Result("no_speech", language=lang, seconds=time.time() - t0)
    return Result("ready", words, lang, seconds=time.time() - t0)


if __name__ == "__main__":  # УСТАНОВИТЬ-СУБТИТРЫ.bat: заранее скачать и проверить модель
    import sys
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not installed():
        print("ОШИБКА: faster-whisper не установлен")
        sys.exit(1)
    try:
        model()
    except Exception as e:  # noqa: BLE001
        print(f"ОШИБКА: {e}")
        sys.exit(1)
    print(f"Готово: модель {model_name()} загружена, субтитры будут работать.")
