"""База данных (SQLite). Пользователи, привязка Telegram, каналы, клипы и доставка."""
from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .plans import TRIAL_DAYS, Plan, effective_plan
from .sources import parse_source

RU_LANGS = ("ru", "uk", "be", "kk", "uz", "ky", "tg", "hy", "az")


def lang_of(code: str | None) -> str:
    """Код языка телефона или Telegram -> ru (Россия и СНГ) или en (все остальные)."""
    return "ru" if (code or "ru").lower()[:2] in RU_LANGS else "en"


def is_en(user) -> bool:
    return bool(user is not None and user["lang"] == "en")


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,          -- apple | google | telegram | dev
    provider_sub TEXT NOT NULL,      -- id пользователя у провайдера
    email TEXT,
    name TEXT,
    created REAL NOT NULL,
    trial_until REAL,
    plan TEXT,                       -- standard | pro (оплаченный)
    plan_until REAL,
    telegram_chat_id INTEGER UNIQUE,
    telegram_username TEXT,
    lang TEXT,                       -- ru | en: язык бота, подписей и уведомлений
    UNIQUE (provider, provider_sub)
);
CREATE TABLE IF NOT EXISTS link_tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS follows (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,           -- ключ «площадка:имя», например twitch:nightowl
    created REAL NOT NULL,
    PRIMARY KEY (user_id, channel)
);
CREATE TABLE IF NOT EXISTS blocked_channels (
    channel TEXT PRIMARY KEY,        -- стример попросил не нарезать его канал
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    stream_id TEXT NOT NULL,         -- одна запись стрима
    file TEXT NOT NULL,
    vertical_file TEXT,
    thumb TEXT,
    reason TEXT,
    kind TEXT,
    created REAL NOT NULL,
    duration REAL,
    moment REAL,                     -- на какой секунде клипа сам момент
    messages TEXT,                   -- сообщения чата вокруг момента (JSON-список строк)
    tg_file_id TEXT,                 -- после первой отправки Telegram отдаёт id, дальше шлём по нему
    tg_vertical_file_id TEXT,
    title TEXT,                      -- заголовок клипа (ИИ или по словам из чата)
    transcript TEXT,                 -- что говорил стример (распознанная речь)
    words TEXT,                      -- слова с таймингом (JSON) для субтитров
    height INTEGER,                  -- качество исходника: 720, 1080, 1440...
    trim_start REAL DEFAULT 0,       -- обычный клип короче длинного (Max): сколько отрезать в начале
    trim_end REAL DEFAULT 0          -- и в конце
);
CREATE TABLE IF NOT EXISTS tg_files (
    name TEXT PRIMARY KEY,           -- файл версии клипа (качество, длина, вертикаль)
    file_id TEXT NOT NULL            -- id в Telegram: загружаем один раз, дальше шлём по нему
);
CREATE TABLE IF NOT EXISTS deliveries (
    clip_id TEXT NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stream_id TEXT NOT NULL,
    created REAL NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    fav INTEGER DEFAULT 0,           -- ❤️ человек отметил клип как любимый
    PRIMARY KEY (clip_id, user_id)
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    plan TEXT NOT NULL,
    stars INTEGER NOT NULL,
    charge_id TEXT,                  -- id платежа в Telegram, нужен для возврата
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS push_tokens (
    token TEXT PRIMARY KEY,          -- Expo push token телефона
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    clip_id TEXT NOT NULL,           -- без внешнего ключа: история решений переживёт удаление файлов клипа
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action TEXT NOT NULL,            -- approved | rejected
    reason TEXT,                     -- почему отклонил: boring | ai_error | wrong_part | bad_audio | length
    channel TEXT, kind TEXT, score INTEGER,
    created REAL NOT NULL,
    PRIMARY KEY (clip_id, user_id)
);
CREATE TABLE IF NOT EXISTS ratings (
    clip_id TEXT NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    value INTEGER NOT NULL,          -- 1 понравился, -1 нет
    channel TEXT NOT NULL,           -- копия канала и причины: статистика переживёт удаление файлов
    kind TEXT,
    created REAL NOT NULL,
    PRIMARY KEY (clip_id, user_id)
);
-- ---------- длинные видео: файл, ссылка, встреча, мероприятие ----------
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,              -- upload | url | meeting | event (live идёт старым путём через воркеры)
    platform TEXT,                   -- file | youtube | vimeo | link | zoom | meet | teams
    title TEXT,
    ref TEXT,                        -- ссылка, id загрузки или id записи встречи
    scenario TEXT NOT NULL,          -- auto | stream | podcast | interview | lecture | webinar | meeting | event
    status TEXT NOT NULL,            -- queued | ingest | transcribe | speakers | analyze | detect | generate | done | failed
    progress REAL DEFAULT 0,         -- 0..1 всего пути
    duration REAL,                   -- длина видео, секунды
    file TEXT,                       -- исходник на диске (удаляется через несколько дней)
    thumb TEXT,
    speakers TEXT,                   -- JSON-список: кого распознал движок
    clips INTEGER DEFAULT 0,
    error TEXT,
    created REAL NOT NULL,
    finished REAL
);
CREATE TABLE IF NOT EXISTS transcript_segments (
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    start REAL NOT NULL,
    end REAL NOT NULL,
    speaker TEXT,
    text TEXT NOT NULL,
    words TEXT                       -- JSON [[start, end, word], ...]
);
CREATE TABLE IF NOT EXISTS highlights (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    start REAL NOT NULL,
    end REAL NOT NULL,
    score INTEGER NOT NULL,          -- 0..100
    scenario TEXT,
    reason TEXT,
    title TEXT,
    quote TEXT,
    speaker TEXT,
    emotion TEXT,
    signals TEXT,                    -- JSON-список сигналов: цитата, смена спикера, смех...
    clip_id TEXT                     -- готовый клип
);
CREATE TABLE IF NOT EXISTS integrations (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    service TEXT NOT NULL,           -- zoom | meet | teams
    account TEXT,
    access_token TEXT,
    refresh_token TEXT,
    expires REAL,
    created REAL NOT NULL,
    PRIMARY KEY (user_id, service)
);
CREATE TABLE IF NOT EXISTS hours_used (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month TEXT NOT NULL,             -- 2026-11
    hours REAL NOT NULL DEFAULT 0,
    ai_clips INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, month)
);
CREATE TABLE IF NOT EXISTS hour_packs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    hours REAL NOT NULL,             -- докупленные часы, не сгорают в конце месяца
    left REAL NOT NULL,
    price_usd REAL,
    ref TEXT,                        -- id платежа
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,              -- business | event
    text TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS optout_requests (
    id INTEGER PRIMARY KEY,
    channel TEXT NOT NULL,           -- ключ «площадка:имя»
    contact TEXT NOT NULL,           -- как связаться со стримером для проверки
    text TEXT,
    status TEXT NOT NULL DEFAULT 'new',  -- new | blocked | rejected
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sources_user ON sources(user_id, created);
CREATE INDEX IF NOT EXISTS segments_source ON transcript_segments(source_id, start);
CREATE INDEX IF NOT EXISTS follows_channel ON follows(channel);
CREATE INDEX IF NOT EXISTS deliveries_user ON deliveries(user_id, created);
"""

def normalize_channel(text: str, platform: str | None = None) -> str | None:
    """Ссылка или ник -> ключ канала «площадка:имя». None, если это не похоже на канал."""
    src = parse_source(text, platform)
    return src.key if src else None


class DB:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.lock = threading.RLock()

    def _migrate(self) -> None:
        """Добавляет новые колонки в старую базу, чтобы обновление сервера не теряло данные."""
        types = {"trim_start": "REAL DEFAULT 0", "trim_end": "REAL DEFAULT 0", "height": "INTEGER",
                 "fav": "INTEGER DEFAULT 0", "score": "INTEGER", "stream_at": "REAL", "viewer_clips": "INTEGER", "paused": "INTEGER DEFAULT 0",
                 "clip_before": "REAL", "clip_after": "REAL"}
        # субтитры: статус распознавания речи (ready | no_speech | working | error | off | unavailable), язык, ошибка
        types.update({"sub_status": "TEXT", "sub_lang": "TEXT", "sub_error": "TEXT"})
        for table, cols in (("clips", ("title", "transcript", "words", "height", "trim_start", "trim_end",
                                       # клипы из длинных видео: откуда и почему AI выбрал момент
                                       "source_id", "highlight_id", "scenario", "score", "status", "speaker",
                                       "quote", "emotion", "signals", "stream_at", "cam", "viewer_clips",
                                       "sub_status", "sub_lang", "sub_error")),
                            ("users", ("lang", "clip_before", "clip_after")), ("deliveries", ("fav",)),
                            # запас клипа по кнопке «Клип»: секунды до и после нажатия (у канала своя настройка)
                            ("follows", ("paused", "clip_before", "clip_after"))):
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            for col in cols:
                if col not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {types.get(col, 'TEXT')}")

    def clip_timing(self, user_id: int, channel: str | None = None) -> tuple[float | None, float | None]:
        """Сколько секунд до и после нажатия «Клип» берёт этот человек: настройка канала, иначе общая. None = по умолчанию."""
        row = self.one("SELECT clip_before, clip_after FROM users WHERE id=?", (user_id,))
        before, after = (row["clip_before"], row["clip_after"]) if row else (None, None)
        if channel:
            f = self.one("SELECT clip_before, clip_after FROM follows WHERE user_id=? AND channel=?", (user_id, channel))
            if f:
                before = f["clip_before"] if f["clip_before"] is not None else before
                after = f["clip_after"] if f["clip_after"] is not None else after
        return before, after

    def set_clip_timing(self, user_id: int, before: float | None, after: float | None, channel: str | None = None) -> bool:
        if channel:
            with self.lock:
                cur = self.conn.execute("UPDATE follows SET clip_before=?, clip_after=? WHERE user_id=? AND channel=?",
                                        (before, after, user_id, channel))
                self.conn.commit()
            return cur.rowcount > 0
        with self.lock:
            self.conn.execute("UPDATE users SET clip_before=?, clip_after=? WHERE id=?", (before, after, user_id))
            self.conn.commit()
        return True

    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    # ---------- пользователи ----------
    def upsert_user(self, provider: str, sub: str, email: str | None = None,
                    name: str | None = None, now: float | None = None) -> sqlite3.Row:
        now = now or time.time()
        row = self.one("SELECT * FROM users WHERE provider=? AND provider_sub=?", (provider, sub))
        if row:
            if email and email != row["email"]:
                self.x("UPDATE users SET email=? WHERE id=?", (email, row["id"]))
            return self.user(row["id"])
        uid = self.x("INSERT INTO users (provider, provider_sub, email, name, created, trial_until) "
                     "VALUES (?,?,?,?,?,?)", (provider, sub, email, name, now, now + TRIAL_DAYS * 86400))
        return self.user(uid)

    def set_lang(self, uid: int, code: str | None) -> None:
        if code:
            self.x("UPDATE users SET lang=? WHERE id=?", (lang_of(code), uid))

    def user(self, uid: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM users WHERE id=?", (uid,))

    def user_by_chat(self, chat_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM users WHERE telegram_chat_id=?", (chat_id,))

    def plan_of(self, user: sqlite3.Row, now: float | None = None) -> Plan | None:
        return effective_plan(user["plan"], user["plan_until"], user["trial_until"], now or time.time())

    def set_plan(self, uid: int, plan: str | None, until: float | None) -> None:
        self.x("UPDATE users SET plan=?, plan_until=? WHERE id=?", (plan, until, uid))

    def delete_user(self, uid: int) -> None:
        self.x("DELETE FROM users WHERE id=?", (uid,))

    # ---------- файлы в Telegram ----------
    def tg_file(self, name: str) -> str | None:
        r = self.one("SELECT file_id FROM tg_files WHERE name=?", (name,))
        return r["file_id"] if r else None

    def set_tg_file(self, name: str, file_id: str) -> None:
        self.x("INSERT OR REPLACE INTO tg_files VALUES (?,?)", (name, file_id))

    # ---------- оценки и статистика ----------
    def rate(self, clip_id: str, uid: int, value: int) -> bool:
        clip = self.clip(clip_id)
        if clip is None:
            return False
        if value == 0:
            self.x("DELETE FROM ratings WHERE clip_id=? AND user_id=?", (clip_id, uid))
        else:
            self.x("INSERT OR REPLACE INTO ratings VALUES (?,?,?,?,?,?)",
                   (clip_id, uid, 1 if value > 0 else -1, clip["channel"], clip["kind"], time.time()))
        return True

    def set_fav(self, clip_id: str, uid: int, on: bool) -> bool:
        if not self.has_clip(uid, clip_id):
            return False
        self.x("UPDATE deliveries SET fav=? WHERE clip_id=? AND user_id=?", (int(on), clip_id, uid))
        return True

    def favs(self, uid: int) -> set[str]:
        return {r["clip_id"] for r in self.q("SELECT clip_id FROM deliveries WHERE user_id=? AND fav=1", (uid,))}

    def my_ratings(self, uid: int) -> dict[str, int]:
        return {r["clip_id"]: r["value"] for r in self.q("SELECT clip_id, value FROM ratings WHERE user_id=?", (uid,))}

    def stats(self, now: float | None = None) -> dict:
        """Главные цифры для владельца: пользователи, оплаты, клипы, что нравится."""
        now = now or time.time()
        day, week = now - 86400, now - 7 * 86400
        one = lambda sql, *a: self.one(sql, a)[0] or 0  # noqa: E731
        paying = {r["plan"]: r["n"] for r in self.q(
            "SELECT plan, COUNT(*) n FROM users WHERE plan IS NOT NULL AND plan_until>? GROUP BY plan", (now,))}
        kinds = {r["kind"]: {"up": r["up"], "down": r["down"]} for r in self.q(
            "SELECT kind, SUM(value>0) up, SUM(value<0) down FROM ratings GROUP BY kind")}
        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "new_users_7d": one("SELECT COUNT(*) FROM users WHERE created>?", week),
            "trial_active": one("SELECT COUNT(*) FROM users WHERE trial_until>? AND (plan IS NULL OR plan_until<?)",
                                now, now),
            "paying": paying,
            "telegram_linked": one("SELECT COUNT(*) FROM users WHERE telegram_chat_id IS NOT NULL"),
            "channels_followed": one("SELECT COUNT(DISTINCT channel) FROM follows"),
            "clips_24h": one("SELECT COUNT(*) FROM clips WHERE created>?", day),
            "deliveries_24h": one("SELECT COUNT(*) FROM deliveries WHERE created>?", day),
            "stars_30d": one("SELECT SUM(stars) FROM payments WHERE created>?", now - 30 * 86400),
            "ratings_by_kind": kinds,
        }

    # ---------- пуш-уведомления ----------
    def add_push_token(self, uid: int, token: str) -> None:
        self.x("INSERT OR REPLACE INTO push_tokens VALUES (?,?,?)", (token, uid, time.time()))

    def remove_push_token(self, token: str) -> None:
        self.x("DELETE FROM push_tokens WHERE token=?", (token,))

    def push_tokens(self, uids: list[int]) -> list[str]:
        if not uids:
            return []
        marks = ",".join("?" * len(uids))
        return [r["token"] for r in self.q(f"SELECT token FROM push_tokens WHERE user_id IN ({marks})", tuple(uids))]

    # ---------- привязка Telegram ----------
    def new_link_token(self, uid: int, ttl: float = 3600) -> str:
        token = secrets.token_urlsafe(24)  # до 64 символов, подходит для /start
        self.x("DELETE FROM link_tokens WHERE user_id=? OR expires<?", (uid, time.time()))
        self.x("INSERT INTO link_tokens VALUES (?,?,?)", (token, uid, time.time() + ttl))
        return token

    def use_link_token(self, token: str, chat_id: int, username: str | None) -> sqlite3.Row | None:
        """Привязывает чат к аккаунту из приложения. Если чат уже был у «телеграм-аккаунта»
        (человек сначала пользовался только ботом), его каналы переносятся в аккаунт приложения."""
        with self.lock:
            row = self.one("SELECT * FROM link_tokens WHERE token=?", (token,))
            if not row or row["expires"] < time.time():
                return None
            uid = row["user_id"]
            self.x("DELETE FROM link_tokens WHERE token=?", (token,))
            old = self.user_by_chat(chat_id)
            if old and old["id"] != uid:
                self.x("UPDATE users SET telegram_chat_id=NULL WHERE id=?", (old["id"],))
                if old["provider"] == "telegram":
                    self.x("INSERT OR IGNORE INTO follows (user_id, channel, created) SELECT ?, channel, created FROM follows "
                           "WHERE user_id=?", (uid, old["id"]))
                    self.delete_user(old["id"])
            self.x("UPDATE users SET telegram_chat_id=NULL WHERE id=?", (uid,))
            self.x("UPDATE users SET telegram_chat_id=?, telegram_username=? WHERE id=?",
                   (chat_id, username, uid))
            return self.user(uid)

    # ---------- каналы ----------
    def follows(self, uid: int) -> list[str]:
        return [r["channel"] for r in self.q("SELECT channel FROM follows WHERE user_id=? ORDER BY created", (uid,))]

    def follow(self, uid: int, channel: str) -> str:
        """ok | exists | limit | blocked | no_plan"""
        user = self.user(uid)
        plan = self.plan_of(user)
        if plan is None:
            return "no_plan"
        if self.is_blocked(channel):
            return "blocked"
        current = self.follows(uid)
        if channel in current:
            return "exists"
        if len(current) >= plan.channels:
            return "limit"
        self.x("INSERT INTO follows (user_id, channel, created) VALUES (?,?,?)", (uid, channel, time.time()))
        return "ok"

    def unfollow(self, uid: int, channel: str) -> bool:
        before = len(self.follows(uid))
        self.x("DELETE FROM follows WHERE user_id=? AND channel=?", (uid, channel))
        return len(self.follows(uid)) < before

    def followers(self, channel: str) -> list[sqlite3.Row]:
        """Кто сейчас ждёт клипы с канала. Кто нажал «Стоп», не считается: ему не пишем, не шлём и часы не тратим."""
        return self.q("SELECT u.* FROM users u JOIN follows f ON f.user_id=u.id WHERE f.channel=? AND COALESCE(f.paused, 0)=0",
                      (channel,))

    def set_paused(self, uid: int, channel: str, on: bool) -> bool:
        if channel not in self.follows(uid):
            return False
        self.x("UPDATE follows SET paused=? WHERE user_id=? AND channel=?", (1 if on else 0, uid, channel))
        return True

    def paused(self, uid: int) -> set[str]:
        return {r["channel"] for r in self.q("SELECT channel FROM follows WHERE user_id=? AND paused=1", (uid,))}

    def wanted_channels(self, now: float | None = None) -> list[tuple[str, bool]]:
        """Каналы, которые нужно записывать: (канал, есть ли подписчик Pro). Только у кого действует тариф.
        Telegram не обязателен: клипы приходят и в приложение."""
        now = now or time.time()
        result: dict[str, bool] = {}
        for r in self.q("SELECT f.channel, u.* FROM follows f JOIN users u ON u.id=f.user_id "
                        "WHERE COALESCE(f.paused, 0)=0 AND f.channel NOT IN (SELECT channel FROM blocked_channels)"):
            plan = effective_plan(r["plan"], r["plan_until"], r["trial_until"], now)
            if plan is None:
                continue
            if plan.hours is not None and (self.hours_left(r["id"], plan, now) or 0) <= 0:
                continue  # часы обработки закончились: этому человеку эфир больше не пишем
            result[r["channel"]] = result.get(r["channel"], False) or plan.priority
        # сначала каналы с Pro-подписчиками, потом по числу подписчиков
        counts = {r["channel"]: r["n"] for r in self.q("SELECT channel, COUNT(*) n FROM follows GROUP BY channel")}
        return sorted(result.items(), key=lambda kv: (not kv[1], -counts.get(kv[0], 0), kv[0]))

    def block_channel(self, channel: str) -> None:
        self.x("INSERT OR IGNORE INTO blocked_channels VALUES (?,?)", (channel, time.time()))
        self.x("DELETE FROM follows WHERE channel=?", (channel,))

    def is_blocked(self, channel: str) -> bool:
        return self.one("SELECT 1 FROM blocked_channels WHERE channel=?", (channel,)) is not None

    # ---------- клипы ----------
    def add_clip(self, **c) -> None:
        cols = ",".join(c)
        self.x(f"INSERT INTO clips ({cols}) VALUES ({','.join('?' * len(c))})", tuple(c.values()))

    def clip(self, clip_id: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM clips WHERE id=?", (clip_id,))

    def set_clip(self, clip_id: str, **fields) -> None:
        sets = ",".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE clips SET {sets} WHERE id=?", (*fields.values(), clip_id))

    def received_in_stream(self, uid: int, stream_id: str) -> int:
        # клипы, которые человек вырезал сам, в лимит авто-клипов не входят
        return self.one("SELECT COUNT(*) n FROM deliveries d JOIN clips c ON c.id=d.clip_id "
                        "WHERE d.user_id=? AND d.stream_id=? AND COALESCE(c.kind,'')!='user'",
                        (uid, stream_id))["n"]

    def add_delivery(self, clip_id: str, uid: int, stream_id: str, sent: bool) -> None:
        self.x("INSERT OR REPLACE INTO deliveries (clip_id, user_id, stream_id, created, sent) VALUES (?,?,?,?,?)",
               (clip_id, uid, stream_id, time.time(), int(sent)))

    def user_clips(self, uid: int, limit: int = 100) -> list[sqlite3.Row]:
        return self.q("SELECT c.* FROM clips c JOIN deliveries d ON d.clip_id=c.id "
                      "WHERE d.user_id=? ORDER BY c.created DESC LIMIT ?", (uid, limit))

    def usage(self, uid: int, now: float | None = None) -> dict:
        """Сколько человек уже получил: для экрана «Профиль»."""
        now = now or time.time()
        one = lambda sql, *a: self.one(sql, (uid, *a))["n"]
        base = "SELECT COUNT(*) n FROM deliveries d JOIN clips c ON c.id=d.clip_id WHERE d.user_id=?"
        return {**self.hours(uid, now), "channels": len(self.follows(uid)),
                "clips_today": one(base + " AND d.created>=?", now - 86400),
                "clips_month": one(base + " AND d.created>=?", now - 30 * 86400),
                "my_clips_month": one(base + " AND c.kind='user' AND d.created>=?", now - 30 * 86400),
                "clips_total": one(base)}

    def has_clip(self, uid: int, clip_id: str) -> bool:
        return self.one("SELECT 1 FROM deliveries WHERE user_id=? AND clip_id=?", (uid, clip_id)) is not None

    def clips_since(self, channel: str, since: float) -> int:
        return self.one("SELECT COUNT(*) n FROM clips WHERE channel=? AND created>=?", (channel, since))["n"]

    def old_clips(self, before: float) -> list[sqlite3.Row]:
        # любимые (❤️) клипы не удаляем
        return self.q("SELECT * FROM clips WHERE created<? AND id NOT IN "
                      "(SELECT clip_id FROM deliveries WHERE fav=1)", (before,))

    def delete_clip(self, clip_id: str) -> None:
        self.x("DELETE FROM clips WHERE id=?", (clip_id,))

    # ---------- длинные видео ----------
    def add_source(self, **x) -> sqlite3.Row:
        self.x(f"INSERT INTO sources ({','.join(x)}) VALUES ({','.join('?' * len(x))})", tuple(x.values()))
        return self.source(x["id"])

    def source(self, sid: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM sources WHERE id=?", (sid,))

    def set_source(self, sid: str, **fields) -> None:
        sets = ",".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE sources SET {sets} WHERE id=?", (*fields.values(), sid))

    def user_sources(self, uid: int, limit: int = 30) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM sources WHERE user_id=? ORDER BY created DESC LIMIT ?", (uid, limit))

    def next_source(self) -> sqlite3.Row | None:
        """Следующее видео в очередь: сначала у кого тариф с приоритетом, потом по времени."""
        now = time.time()
        rows = self.q("SELECT s.*, u.plan, u.plan_until, u.trial_until FROM sources s JOIN users u ON u.id=s.user_id "
                      "WHERE s.status='queued' ORDER BY s.created")
        if not rows:
            return None
        prio = lambda r: not (effective_plan(r["plan"], r["plan_until"], r["trial_until"], now) or Plan("x", "", 0, 0, 0, False, False)).priority  # noqa: E731
        return sorted(rows, key=lambda r: (prio(r), r["created"]))[0]

    def delete_source(self, uid: int, sid: str) -> bool:
        before = self.one("SELECT 1 FROM sources WHERE id=? AND user_id=?", (sid, uid))
        self.x("DELETE FROM sources WHERE id=? AND user_id=?", (sid, uid))
        return before is not None

    def add_segments(self, sid: str, segs: list[tuple]) -> None:
        with self.lock:
            self.conn.executemany("INSERT INTO transcript_segments VALUES (?,?,?,?,?,?)", [(sid, *s) for s in segs])

    def add_highlight(self, **h) -> None:
        self.x(f"INSERT INTO highlights ({','.join(h)}) VALUES ({','.join('?' * len(h))})", tuple(h.values()))

    def review(self, uid: int, clip_id: str, status: str, reason: str | None = None) -> bool:
        if not self.has_clip(uid, clip_id):
            return False
        self.x("UPDATE clips SET status=? WHERE id=?", (status, clip_id))
        if status == "pending":
            self.x("DELETE FROM reviews WHERE clip_id=? AND user_id=?", (clip_id, uid))
        else:
            c = self.clip(clip_id)
            # решения и причины отказа копятся для обучения ИИ под вкус каждого автора
            self.x("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?,?)",
                   (clip_id, uid, status, reason if status == "rejected" else None,
                    c["channel"] if c else None, c["kind"] if c else None,
                    c["score"] if c and "score" in c.keys() else None, time.time()))
        return True

    def acceptance(self, uid: int, since: float = 0.0) -> dict:
        """Главная метрика: какую долю найденных ИИ моментов человек принимает.
        Свои клипы (кнопка «Клип») не считаются: их выбрал не ИИ."""
        rows = self.q("SELECT c.channel, COALESCE(c.status, 'approved') st, COUNT(*) n FROM deliveries d "
                      "JOIN clips c ON c.id=d.clip_id WHERE d.user_id=? AND c.kind!='user' AND d.created>=? "
                      "GROUP BY c.channel, st", (uid, since))
        def pack(rs):
            n = {k: sum(r["n"] for r in rs if r["st"] == k) for k in ("approved", "rejected", "pending")}
            decided = n["approved"] + n["rejected"]
            return {**n, "found": sum(n.values()), "rate": round(n["approved"] / decided, 3) if decided else None}
        reasons = {r["reason"]: r["n"] for r in self.q(
            "SELECT reason, COUNT(*) n FROM reviews WHERE user_id=? AND action='rejected' AND reason IS NOT NULL "
            "AND created>=? GROUP BY reason", (uid, since))}
        chans = sorted({r["channel"] for r in rows})
        return {**pack(rows), "reasons": reasons,
                "channels": {ch: pack([r for r in rows if r["channel"] == ch]) for ch in chans}}

    # ---------- часы обработки ----------
    @staticmethod
    def month(now: float | None = None) -> str:
        return time.strftime("%Y-%m", time.gmtime(now or time.time()))

    def hours(self, uid: int, now: float | None = None) -> dict:
        r = self.one("SELECT hours, ai_clips FROM hours_used WHERE user_id=? AND month=?", (uid, self.month(now)))
        extra = self.one("SELECT COALESCE(SUM(left), 0) n FROM hour_packs WHERE user_id=?", (uid,))["n"]
        return {"hours_used": round(r["hours"], 2) if r else 0.0, "ai_clips_used": r["ai_clips"] if r else 0,
                "hours_extra": round(extra, 2)}

    def hours_left(self, uid: int, plan: Plan, now: float | None = None) -> float | None:
        """Сколько часов ещё можно обработать: остаток тарифа + докупленные. None = без лимита."""
        if plan.hours is None:
            return None
        h = self.hours(uid, now)
        return max(0.0, plan.hours - h["hours_used"]) + h["hours_extra"]

    def spend_hours(self, uid: int, plan: Plan, hours: float, clips: int = 0, now: float | None = None) -> None:
        """Списывает часы: сначала из тарифа, остаток — из докупленных пакетов (старые первыми)."""
        m = self.month(now)
        with self.lock:
            used = self.hours(uid, now)["hours_used"]
            from_plan = hours if plan.hours is None else max(0.0, min(hours, plan.hours - used))
            self.x("INSERT INTO hours_used (user_id, month, hours, ai_clips) VALUES (?,?,?,?) "
                   "ON CONFLICT(user_id, month) DO UPDATE SET hours=hours+excluded.hours, ai_clips=ai_clips+excluded.ai_clips",
                   (uid, m, hours, clips))
            rest = hours - from_plan
            for pack in self.q("SELECT id, left FROM hour_packs WHERE user_id=? AND left>0 ORDER BY created", (uid,)):
                if rest <= 0:
                    break
                take = min(rest, pack["left"])
                self.x("UPDATE hour_packs SET left=left-? WHERE id=?", (take, pack["id"]))
                rest -= take

    def add_hours(self, uid: int, hours: float, price_usd: float | None, ref: str | None) -> None:
        self.x("INSERT INTO hour_packs (user_id, hours, left, price_usd, ref, created) VALUES (?,?,?,?,?,?)",
               (uid, hours, hours, price_usd, ref, time.time()))

    # ---------- встречи: подключённые Zoom / Meet / Teams ----------
    def integrations(self, uid: int) -> dict[str, sqlite3.Row]:
        return {r["service"]: r for r in self.q("SELECT * FROM integrations WHERE user_id=?", (uid,))}

    def set_integration(self, uid: int, service: str, account: str | None, access: str, refresh: str | None,
                        expires: float | None) -> None:
        self.x("INSERT OR REPLACE INTO integrations VALUES (?,?,?,?,?,?,?)",
               (uid, service, account, access, refresh, expires, time.time()))

    def drop_integration(self, uid: int, service: str) -> None:
        self.x("DELETE FROM integrations WHERE user_id=? AND service=?", (uid, service))

    def add_quote(self, uid: int, kind: str, text: str) -> None:
        self.x("INSERT INTO quotes (user_id, kind, text, created) VALUES (?,?,?,?)", (uid, kind, text, time.time()))

    # ---------- стримеры: заявки «не нарезайте мой канал» ----------
    def add_optout(self, channel: str, contact: str, text: str) -> int:
        return self.x("INSERT INTO optout_requests (channel, contact, text, created) VALUES (?,?,?,?)",
                      (channel, contact, text, time.time()))

    def optouts(self, status: str = "new") -> list[sqlite3.Row]:
        return self.q("SELECT * FROM optout_requests WHERE status=? ORDER BY created", (status,))

    def channel_clips(self, channel: str) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM clips WHERE channel=?", (channel,))
