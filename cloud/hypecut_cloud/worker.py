"""Облачная нарезка: один стрим записывается один раз, клипы рассылаются всем подписчикам канала."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from hypecut.capture import StreamOffline, StreamRecorder
from hypecut.chat import chat_messages
from hypecut.clipper import build_clip, make_thumbnail, mean_volume
from hypecut.detector import AudioPeakDetector, ChatSpikeDetector, Trigger

from . import enhance, measure, variants
from .config import Config
from .db import DB, is_en
from .plans import can_receive
from .sources import Source, from_key
from .telegram_api import TelegramAPI

log = logging.getLogger(__name__)
CLIP_CMD = re.compile(r"^\s*!(clip|клип)\b", re.I)


def moment_score(trig: Trigger, chat_clips: int = 0) -> int:
    """Насколько яркий момент, 0..100: для очереди «Ждут решения» и кнопки «Принять все от 80»."""
    if trig.kind == "chat":      # score = во сколько раз чат громче обычного
        base = 50 + 12 * (trig.score - 1)
    elif trig.kind == "audio":   # score = на сколько dB громче обычного
        base = 45 + 3 * trig.score
    elif trig.kind == "viewers":  # score = сколько зрителей сделали клип или написали !clip
        base = 60 + 8 * trig.score
    else:
        base = 70
    return int(max(1, min(99, round(base + 4 * chat_clips))))


class SourceRecorder(StreamRecorder):
    """Запись с любой площадки: сначала streamlink, а если он не справился, ссылку на поток даёт yt-dlp."""

    def __init__(self, source: Source, *args, max_height: int = 1080):
        super().__init__(source.name, *args)
        self.source = source
        self.max_height = max_height

    def open_stream(self):
        from streamlink import Streamlink
        from streamlink.options import Options

        session = Streamlink()
        opts = Options({"disable-ads": True}) if self.source.platform == "twitch" else None
        streams = {}
        err = None
        try:
            streams = session.streams(self.source.url, options=opts) if opts else session.streams(self.source.url)
        except Exception as e:
            err = e
            log.warning("streamlink не открыл %s: %s", self.source.key, e)
        if not streams:
            direct = _ytdlp_url(self.source.url)
            if not direct:
                if err is not None:  # не «офлайн», а настоящая ошибка: покажем её в приложении
                    raise RuntimeError(f"streamlink: {err}")
                raise StreamOffline()
            streams = session.streams(("hls://" if ".m3u8" in direct else "httpstream://") + direct)
            if not streams:
                raise StreamOffline()
        stream = streams.get(pick_quality(list(streams), self.max_height)) or streams.get("best")
        return stream.open()


def pick_quality(names: list[str], max_height: int) -> str:
    """Лучшее качество не выше нужного: из 1440p60, 1080p60, 720p60... для тарифа 1080 выберет 1080p60."""
    best, best_key = "best", (0, 0)
    for n in names:
        m = re.match(r"^(\d+)p(\d+)?", n)
        if not m:
            continue
        key = (int(m.group(1)), int(m.group(2) or 30))
        if key[0] <= max_height and key > best_key:
            best, best_key = n, key
    return best


def _ytdlp_url(url: str) -> str | None:
    """Прямая ссылка на живой поток через yt-dlp (если он установлен)."""
    try:
        p = subprocess.run(["yt-dlp", "-g", "--no-warnings", "-f", "best", url],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [x for x in p.stdout.splitlines() if x.startswith("http")]
    return lines[0] if p.returncode == 0 and lines else None


class Dispatcher:
    """Рассылает готовый клип подписчикам канала с учётом их тарифа."""

    def __init__(self, cfg: Config, db: DB, api: TelegramAPI | None, push=None):
        self.cfg, self.db, self.api, self.push = cfg, db, api, push

    async def announce_live(self, channel: str) -> int:
        """Сообщает подписчикам, что стример вышел в эфир."""
        src = from_key(channel)
        name = src.name.lstrip("@")
        users = [u for u in self.db.followers(channel) if self.db.plan_of(u)]
        if self.api:
            for u in users:
                if u["telegram_chat_id"]:
                    await self.api.send_message(u["telegram_chat_id"],
                                                f"🔴 {name} в эфире на {src.title}. Ловлю лучшие моменты."
                                                if not is_en(u) else
                                                f"🔴 {name} is live on {src.title}. Catching the best moments.")
        if self.push:
            for en in (False, True):
                group = [u["id"] for u in users if is_en(u) == en]
                if group:
                    await self.push.send(group, f"🔴 {name} " + ("is live" if en else "в эфире"),
                                         f"{src.title}: " + ("HypeCut is watching and will send clips" if en else
                                                             "HypeCut уже смотрит стрим и пришлёт клипы"),
                                         {"channel": channel})
        return len(users)

    async def hours_out(self, user) -> bool:
        """Часы закончились посреди эфира: запись для человека останавливается, говорим ему об этом один раз в месяц."""
        key = (user["id"], self.db.month())
        sent = getattr(self, "_hours_out", set())
        self._hours_out = sent
        if key in sent:
            return False
        sent.add(key)
        en = is_en(user)
        title = "Processing hours are over" if en else "Часы обработки закончились"
        body = ("HypeCut paused recording. Add hours or upgrade to keep catching moments." if en else
                "HypeCut остановил запись эфира. Добавь часы или смени тариф, чтобы не пропустить моменты.")
        if self.api and user["telegram_chat_id"]:
            try:
                await self.api.send_message(user["telegram_chat_id"], f"⏳ {title}\n{body}")
            except Exception:
                log.exception("Не удалось написать в Telegram")
        if self.push:
            try:
                await self.push.send([user["id"]], title, body, {"screen": "plans"})
            except Exception:
                log.exception("Не удалось отправить пуш")
        return True

    def needs(self, channel: str) -> variants.Want:
        """Что нужно подписчикам канала: лучшее качество, длинные клипы, вертикаль."""
        plans = [p for p in (self.db.plan_of(u) for u in self.db.followers(channel)) if p]
        return variants.Want(max([p.height for p in plans], default=720),
                             any(p.long_clips for p in plans), any(p.vertical for p in plans))

    async def deliver(self, clip_id: str, only: int | None = None) -> int:
        clip = self.db.clip(clip_id)
        if clip is None:
            return 0
        if only is not None:
            # клип, который человек вырезал сам: только ему и только в приложение,
            # в Telegram он отправит его сам из редактора
            self.db.add_delivery(clip_id, only, clip["stream_id"], False)
            return 1
        src = from_key(clip["channel"])
        head = f"🔥 {clip['title']}\n" if clip["title"] else ""
        got: list[int] = []
        for user in self.db.followers(clip["channel"]):
            plan = self.db.plan_of(user)
            if not can_receive(plan, self.db.received_in_stream(user["id"], clip["stream_id"])):
                continue
            if only is None and plan.hours is not None and (self.db.hours_left(user["id"], plan) or 0) <= 0:
                continue  # часы закончились: новые моменты не шлём, свой клип кнопкой всё ещё можно
            ok = False
            if self.api and user["telegram_chat_id"]:
                path, w = await asyncio.to_thread(variants.for_telegram, self.cfg.clips_dir, clip,
                                                  variants.want_for(plan, clip))
                if path:
                    name = path.name
                    caption = (f"{head}HypeCut · {src.name.lstrip('@')} ({src.title}) · {w.height}p\n"
                               f"{clip['reason']} · {datetime.fromtimestamp(clip['created']):%H:%M}\n"
                               f"{src.public()['url']}")
                    cached = self.db.tg_file(name)
                    ok, fid = await self.api.send_video(user["telegram_chat_id"], caption, path=path, file_id=cached)
                    if ok and fid and not cached:
                        self.db.set_tg_file(name, fid)
            # клип в приложении виден в любом случае, даже если Telegram не ответил
            self.db.add_delivery(clip_id, user["id"], clip["stream_id"], ok)
            got.append(user["id"])
        if self.push and got:
            await self.push.send(got, f"🔥 {src.name.lstrip('@')}", clip["title"] or clip["reason"],
                                 {"clip": clip_id})
        return len(got)


class ChannelWorker:
    """Следит за одним каналом: ждёт эфир, пишет буфер, ловит всплески чата и звука, режет клипы."""

    def __init__(self, cfg: Config, db: DB, dispatcher: Dispatcher, channel: str, recorder=None, twitch=None,
                 max_height: int = 720):
        self.cfg, self.db, self.dispatcher, self.channel = cfg, db, dispatcher, channel
        self.twitch = twitch
        self.speed = getattr(dispatcher, "speed", None)  # замеры скорости (data/timings.csv)
        self.on_hours_out = None  # менеджер ставит сюда poke: у кого-то закончились часы
        self.max_height = max_height  # в каком качестве писать стрим: лучшее, что нужно подписчикам
        self.source = from_key(channel)
        # буфер с запасом под длинные клипы Max
        self.recorder = recorder or SourceRecorder(self.source, cfg.quality, cfg.buffers_dir / self.source.safe,
                                                   cfg.segment_seconds, cfg.buffer_seconds, max_height=max_height)
        self.chat = ChatSpikeDetector(cfg.chat_window, cfg.chat_multiplier, cfg.chat_min_messages, cfg.hype_words)
        self.audio = AudioPeakDetector(cfg.audio_db_above)
        self._last = 0.0
        self._announced: str | None = None
        self._tasks: list[asyncio.Task] = []
        self._pending: set[asyncio.Task] = set()
        self.messages: deque[tuple[float, str, str]] = deque(maxlen=2000)

    @property
    def stream_id(self) -> str:
        return f"{self.channel}_{int(self.recorder.started_at or 0)}"

    def _measure_live(self) -> str:
        """Отчёт замеров на каждый эфир: начинается с первого куска записи, заканчивается вместе с эфиром."""
        sid = self.stream_id
        if getattr(self, "_msid", None) != sid:
            self.measure_end()
            self._msid = sid
            measure.start(sid, "live", self.channel, self.source.name.lstrip("@"))
        return sid

    def measure_end(self) -> None:
        if getattr(self, "_msid", None):
            measure.finish(self._msid)
            self._msid = None

    def start(self) -> None:
        self.recorder.on_segment(self._on_segment)
        self._tasks = [asyncio.create_task(self.recorder.run())]
        # чат пока читаем только на Twitch; на других площадках моменты ищутся по звуку
        if self.source.has_chat:
            self._tasks.append(asyncio.create_task(self._chat_loop()))
        if self.source.platform == "twitch" and self.twitch and self.twitch.enabled:
            self._tasks.append(asyncio.create_task(self._viewer_clips_loop()))
        log.info("Слежу за %s", self.channel)

    async def stop(self) -> None:
        for t in [*self._tasks, *self._pending]:
            t.cancel()
        await asyncio.gather(*self._tasks, *self._pending, return_exceptions=True)
        self.measure_end()
        log.info("Перестал следить за %s", self.channel)

    async def _chat_loop(self) -> None:
        while True:
            # к чату подключаемся только во время эфира, чтобы не держать сотни лишних соединений
            while not self.recorder.live:
                await asyncio.sleep(5)
            stream = chat_messages(self.source.name)
            try:
                async for nick, text in stream:
                    now = time.time()
                    self.messages.append((now, nick, text))
                    trig = self.chat.add_message(text, now)
                    if not trig and CLIP_CMD.match(text):
                        trig = self.clip_command(nick, now)
                    if trig:
                        self.fire(trig)
                    if not self.recorder.live:
                        break
            finally:
                await stream.aclose()

    def clip_command(self, nick: str, now: float) -> Trigger | None:
        """Зрители пишут в чат !clip: двое разных за 30 секунд = момент (работает и на маленьких стримах)."""
        self._clip_cmds = [(t, n) for t, n in getattr(self, "_clip_cmds", []) if t > now - 30]
        self._clip_cmds.append((now, nick.lower()))
        who = {n for _, n in self._clip_cmds}
        if len(who) >= 2:
            self._clip_cmds = []
            # момент был за несколько секунд до первой команды
            return Trigger(at=now - 8, reason=f"!clip от {len(who)} зрителей", score=len(who), kind="viewers")
        return None

    async def _viewer_clips_loop(self, every: float = 60) -> None:
        """Сигнал «зрители сами делают клипы»: если за 2 минуты их сделали двое и больше, момент точно яркий."""
        while True:
            await asyncio.sleep(every)
            if not self.recorder.live:
                continue
            now = time.time()
            n = await asyncio.to_thread(self.twitch.recent_clips, self.source.name, now - 120)
            trig = self.viewer_trigger(n, now)
            if trig:
                self.fire(trig)

    @staticmethod
    def viewer_trigger(n: int, now: float) -> Trigger | None:
        # зритель жмёт «клип» секунд через 20–40 после момента, поэтому сдвигаем назад
        return Trigger(at=now - 30, reason=f"клипы зрителей x{n}", score=n, kind="viewers") if n >= 2 else None

    async def _on_segment(self, seg) -> None:
        if self._announced != self.stream_id:
            self._announced = self.stream_id
            try:
                await self.dispatcher.announce_live(self.channel)
            except Exception:
                log.exception("Не удалось сообщить об эфире %s", self.channel)
        self._charge(seg.duration)
        msid = self._measure_live()
        measure.media(msid, seg.duration)
        t0 = time.time()
        level = await mean_volume(seg.path)
        measure.work(msid, time.time() - t0)
        if self.speed:
            self.speed.segment(seg.duration, time.time() - t0)
        if level is None:
            return
        trig = self.audio.add_level(level, at=seg.end - seg.duration / 2)
        if trig:
            self.fire(trig)

    def _charge(self, seconds: float, every: float = 60.0) -> None:
        """Часы обработки: эфир, который HypeCut смотрит, списывается раз в минуту у каждого подписчика канала."""
        self._unbilled = getattr(self, "_unbilled", 0.0) + seconds
        if self._unbilled < every:
            return
        hours, self._unbilled = self._unbilled / 3600, 0.0
        out = False
        for user in self.db.followers(self.channel):
            plan = self.db.plan_of(user)
            if plan is not None and plan.hours is not None:
                try:
                    self.db.spend_hours(user["id"], plan, hours)
                    if (self.db.hours_left(user["id"], plan) or 0) <= 0:
                        out = True
                        task = asyncio.create_task(self.dispatcher.hours_out(user))
                        self._pending.add(task)
                        task.add_done_callback(self._pending.discard)
                except Exception:
                    log.exception("Не удалось списать часы")
        if out and self.on_hours_out:
            self.on_hours_out()  # менеджер пересчитает, какие эфиры писать, и остановит лишние

    def fire(self, trig: Trigger) -> bool:
        if not self.recorder.live or trig.at - self._last < self.cfg.cooldown:
            return False
        self._last = trig.at
        task = asyncio.create_task(self.make_clip(trig))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        return True

    def live_edge(self) -> float | None:
        """Конец последнего записанного куска: самое свежее, что есть на сервере."""
        segs = self.recorder.segments
        return segs[-1].end if self.recorder.live and segs else None

    def buffer_start(self) -> float | None:
        """Начало самого старого куска в буфере: раньше этого момента вырезать уже нельзя."""
        segs = self.recorder.segments
        return segs[0].start if self.recorder.live and segs else None

    async def cut_now(self, user_id: int, seconds: float, behind: float = 0.0) -> str | None:
        """Кнопка «Клип» в приложении: последние seconds секунд того, что человек сейчас видит в плеере.
        behind: на сколько секунд плеер отстаёт от самого свежего куска."""
        behind = max(0.0, behind)
        return await self.cut_range(user_id, behind + seconds, behind)

    async def cut_range(self, user_id: int, start_ago: float, end_ago: float) -> str | None:
        """Отрывок с start_ago до end_ago секунд назад от самого свежего куска.
        end_ago меньше нуля — конец ещё впереди (запас «после нажатия»): make_clip дождётся этих секунд эфира.
        Проверку границ делает API, здесь только перевод в unix time."""
        edge = self.live_edge()
        if edge is None or not start_ago > end_ago:
            return None
        start, end = edge - start_ago, edge - end_ago
        # самый яркий момент обычно за пару секунд до нажатия (или до конца, если «после» нет): туда и наезд камеры
        trig = Trigger(at=max(start, min(end, edge) - 3), reason="твой клип", score=0, kind="user")
        return await self.make_clip(trig, window=(start, end), only_user=user_id)

    async def make_clip(self, trig: Trigger, window: tuple[float, float] | None = None,
                        only_user: int | None = None) -> str | None:
        cfg = self.cfg
        need = self.dispatcher.needs(self.channel)
        extra_pre, extra_post = (cfg.long_extra_pre, cfg.long_extra_post) if need.long and not window else (0.0, 0.0)
        start, end = window or (trig.at - cfg.pre_roll - extra_pre, trig.at + cfg.post_roll + extra_post)
        wait = end - time.time() + cfg.segment_seconds + 1
        t_wait = time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        t_ready = time.time()
        msid = getattr(self, "_msid", None)
        measure.CURRENT.set(msid)  # токены нейросети для заголовка попадут в отчёт этого эфира
        t_work = time.time()
        segments = self.recorder.segments_between(start, end)
        if not segments:
            return None
        base = f"{self.source.safe}_{datetime.fromtimestamp(trig.at):%Y%m%d_%H%M%S}" + \
            (f"_u{only_user}" if only_user is not None else "")
        clip_id, n = base, 2
        while self.db.clip(clip_id):
            clip_id, n = f"{base}_{n}", n + 1
        out = cfg.clips_dir / f"{clip_id}.mp4"
        built: dict = {}
        try:
            await build_clip(segments, start, end, out, info=built)
        except Exception:
            log.exception("Не удалось собрать клип %s", clip_id)
            return None
        thumb = await make_thumbnail(out, out.with_suffix(".jpg"))
        height = await asyncio.to_thread(enhance.video_height, out)
        cam = await asyncio.to_thread(enhance.cam_info, out)  # где вебка и лицо стримера: редактор сразу держит лицо в кадре
        t_cut = time.time()
        around = [(n, m) for t, n, m in self.messages if trig.at - 12 <= t <= trig.at + 20]
        chat = [f"{n}: {m}" for t, n, m in self.messages if trig.at - 12 <= t <= trig.at + 4][-8:]
        chat_clips = len({n.lower() for n, m in around if CLIP_CMD.match(m)})
        # речь стримера: для субтитров в вертикали и для заголовка
        speech_res = await asyncio.to_thread(enhance.speech.transcribe, out)
        words = speech_res.words
        if speech_res.status == "error":
            log.warning("Субтитры для клипа %s не получились: %s", clip_id, speech_res.error)
        transcript = " ".join(w.text for w in words)
        t_speech = time.time()
        title = await asyncio.to_thread(enhance.make_title, self.source.name.lstrip("@"), transcript,
                                        chat, trig.reason)
        t_title = time.time()
        # настоящее начало: клип начинается с ключевого кадра, это может быть на 1–2 с раньше start
        real_start = built.get("start", max(start, segments[0].start))
        duration = round(end - real_start, 1)
        # обычная версия короче длинной: столько отрезать в начале и в конце
        long = need.long and not window
        trim_start = round(max(0.0, trig.at - cfg.pre_roll - real_start), 2) if long else 0.0
        trim_end = round(extra_post, 2) if long else 0.0
        self.db.add_clip(id=clip_id, channel=self.channel, stream_id=self.stream_id, file=out.name,
                         thumb=thumb.name if thumb else None, reason=trig.reason, kind=trig.kind,
                         created=trig.at, duration=duration, moment=round(trig.at - real_start, 1),
                         messages=json.dumps(chat, ensure_ascii=False), title=title,
                         transcript=transcript or None,
                         words=json.dumps([[w.start, w.end, w.text] for w in words], ensure_ascii=False),
                         sub_status=speech_res.status, sub_lang=speech_res.language, sub_error=speech_res.error,
                         height=height, trim_start=trim_start, trim_end=trim_end,
                         # очередь на экране «Эфир»: свои клипы сразу приняты, найденные ждут решения
                         status="approved" if only_user is not None else "pending",
                         score=moment_score(trig, chat_clips), viewer_clips=chat_clips or None,
                         stream_at=round(real_start - (self.recorder.started_at or real_start), 1),
                         cam=json.dumps(cam) if cam else None)
        count = await self.dispatcher.deliver(clip_id, only=only_user)
        measure.work(msid, time.time() - t_work)
        measure.moment(msid, clip_id, kind=trig.kind, score=round(float(trig.score or 0), 1), reason=trig.reason,
                       title=title, at=real_start - (self.recorder.started_at or real_start))
        done = time.time()
        if self.speed:
            self.speed.clip({"time": datetime.now().isoformat(timespec="seconds"), "channel": self.channel, "clip": clip_id,
                             "kind": trig.kind, "clip_seconds": duration, "wait_postroll": t_ready - t_wait,
                             "cut": t_cut - t_ready, "speech": t_speech - t_cut, "title": t_title - t_speech,
                             "deliver": done - t_title, "after_moment_end": done - end, "moment_to_clip": done - trig.at})
        log.info("Клип %s (%sp) разослан %d подписчикам за %.0f с после момента (обработка %.0f с)",
                 clip_id, height, count, done - trig.at, done - t_ready)
        return clip_id


class Manager:
    """Держит запущенными воркеры ровно для тех каналов, на которые кто-то подписан с действующим тарифом."""

    def __init__(self, cfg: Config, db: DB, dispatcher: Dispatcher, worker_factory=None, twitch=None):
        self.cfg, self.db, self.dispatcher = cfg, db, dispatcher
        self.workers: dict[str, ChannelWorker] = {}
        self._factory = worker_factory or (lambda ch: ChannelWorker(
            cfg, db, dispatcher, ch, twitch=twitch, max_height=dispatcher.needs(ch).height))
        self._wake = asyncio.Event()
        self._overflow: set[str] = set()

    def worker(self, key: str) -> ChannelWorker | None:
        return self.workers.get(key)

    def status(self, key: str) -> dict:
        """Идёт ли сейчас эфир у канала, что с записью и сколько клипов сделано за последние 12 часов."""
        w = self.workers.get(key)
        live = bool(w and w.recorder.live)
        if w is None:
            rec = ("max_streams", f"Этот компьютер уже пишет {self.cfg.max_streams} эфира (MAX_STREAMS в config.env)") \
                if key in self._overflow else ("stopped", "Запись выключена: нет тарифа или закончились часы")
        else:
            state = getattr(w.recorder, "state", "") or ""
            rec = ("recording" if live else "error" if state.startswith("ошибка") else "waiting", state)
        return {"live": live, "stream_id": w.stream_id if live else None, "rec": rec[0], "rec_text": rec[1],
                "clips_recent": self.db.clips_since(key, time.time() - 12 * 3600)}

    def poke(self) -> None:
        self._wake.set()

    def _log_states(self) -> None:
        """Пишет в лог каждую смену состояния записи канала: по логу видно, что случилось с эфиром."""
        seen = getattr(self, "_seen", {})
        for key in set(self.workers) | self._overflow | set(seen):
            st = self.status(key) if (key in self.workers or key in self._overflow) else {"rec": "off", "rec_text": "не пишу: Стоп, нет тарифа или часов, или канал удалён"}
            cur = (st["rec"], st["rec_text"])
            if seen.get(key) != cur:
                log.info("Канал %s: %s %s", key, cur[0], cur[1])
                seen[key] = cur
        self._seen = seen

    async def reconcile(self) -> None:
        every = [ch for ch, _ in self.db.wanted_channels()]
        wanted = every[: self.cfg.max_streams]
        self._overflow = set(every[self.cfg.max_streams:])  # нужны, но не влезли: экран скажет почему
        try:
            self._log_states()
        except Exception:
            pass
        for ch in list(self.workers):
            if ch not in wanted:
                await self.workers.pop(ch).stop()
        for ch in wanted:
            w = self.workers.get(ch)
            # подписчику нужно качество выше: перезапускаем запись, но только между эфирами
            if w is not None and not w.recorder.live and \
                    self.dispatcher.needs(ch).height > getattr(w, "max_height", 10 ** 6):
                await self.workers.pop(ch).stop()
            if ch not in self.workers:
                w = self._factory(ch)
                if hasattr(w, "on_hours_out"):
                    w.on_hours_out = self.poke
                w.start()
                self.workers[ch] = w

    def measure_tick(self) -> None:
        """Эфир кончился: отчёт замеров этого эфира готов."""
        for w in self.workers.values():
            if getattr(w, "_msid", None) and not w.recorder.live:
                w.measure_end()

    def cleanup(self) -> int:
        """Удаляет файлы старых клипов: в Telegram они уже есть, место на сервере не бесконечное."""
        removed = 0
        for c in self.db.old_clips(time.time() - self.cfg.clip_keep_days * 86400):
            for name in (c["file"], c["vertical_file"], c["thumb"]):
                if name:
                    (self.cfg.clips_dir / name).unlink(missing_ok=True)
            for f in variants.all_files(self.cfg.clips_dir, c["id"]):
                f.unlink(missing_ok=True)
            self.db.delete_clip(c["id"])
            removed += 1
        old = time.time() - self.cfg.clip_keep_days * 86400
        for f in [*(self.cfg.clips_dir / "highlights").glob("hl_*.mp4"), *(self.cfg.clips_dir / "uploads").glob("u*")]:
            if f.stat().st_mtime < old:
                f.unlink(missing_ok=True)
        for f in self.cfg.clips_dir.glob(".tmp_*"):  # недоделанные версии клипов (сервер выключили посреди сборки)
            if f.stat().st_mtime < time.time() - 3600:
                f.unlink(missing_ok=True)
        return removed

    async def run(self) -> None:
        last_cleanup = 0.0
        try:
            while True:
                try:
                    await self.reconcile()
                    self.measure_tick()
                    if time.time() - last_cleanup > 3600:
                        self.cleanup()
                        last_cleanup = time.time()
                except Exception:
                    log.exception("Ошибка менеджера каналов")
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=30)
                except asyncio.TimeoutError:
                    pass
        finally:
            for w in self.workers.values():
                await w.stop()
