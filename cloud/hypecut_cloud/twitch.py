"""Официальный API Twitch (Helix): поиск стримеров, аватарки и клипы, которые делают сами зрители.

Нужны TWITCH_CLIENT_ID и TWITCH_CLIENT_SECRET (бесплатно на dev.twitch.tv).
Без них всё работает, просто без поиска, аватарок и этого сигнала.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone

import httpx

log = logging.getLogger(__name__)
HELIX = "https://api.twitch.tv/helix"
# публичный адрес и Client-ID сайта twitch.tv (тот же использует streamlink): для статуса эфира без ключей
GQL = "https://gql.twitch.tv/gql"
GQL_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"


class Twitch:
    def __init__(self, client_id: str | None = None, secret: str | None = None,
                 http: httpx.Client | None = None):
        self.client_id = client_id if client_id is not None else os.environ.get("TWITCH_CLIENT_ID", "")
        self.secret = secret if secret is not None else os.environ.get("TWITCH_CLIENT_SECRET", "")
        self.http = http or httpx.Client(timeout=10)
        self._token, self._token_until = "", 0.0
        self._users: dict[str, tuple[float, dict | None]] = {}
        self._ids: dict[str, str] = {}
        self._lock = threading.Lock()
        self._public: dict[str, tuple[float, dict]] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.secret)

    def _auth(self) -> dict:
        with self._lock:
            if time.time() > self._token_until - 60:
                r = self.http.post("https://id.twitch.tv/oauth2/token", params={
                    "client_id": self.client_id, "client_secret": self.secret, "grant_type": "client_credentials"})
                r.raise_for_status()
                d = r.json()
                self._token, self._token_until = d["access_token"], time.time() + d.get("expires_in", 3600)
        return {"Client-Id": self.client_id, "Authorization": f"Bearer {self._token}"}

    def _get(self, path: str, params) -> list[dict]:
        if not self.enabled:
            return []
        try:
            r = self.http.get(HELIX + path, params=params, headers=self._auth())
            if r.status_code == 401:  # токен отозван: берём новый и пробуем ещё раз
                self._token_until = 0
                r = self.http.get(HELIX + path, params=params, headers=self._auth())
            r.raise_for_status()
            return r.json().get("data", [])
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Twitch API %s: %s", path, e)
            return []

    def public_info(self, logins: list[str], ttl: float = 45) -> dict[str, dict]:
        """Эфир сейчас, зрители, начало эфира, название, игра, аватарка. Работает без TWITCH_CLIENT_ID:
        тот же публичный запрос, что делает сайт twitch.tv. Кэш на ttl секунд; если Twitch не ответил, пусто."""
        now = time.time()
        logins = [x.lower() for x in logins if re.fullmatch(r"[a-z0-9_]{1,25}", x.lower())]
        need = [x for x in logins if x not in self._public or self._public[x][0] < now - ttl]
        if need:
            q = ("query { users(logins: %s) { login displayName profileImageURL(width: 150) "
                 "stream { viewersCount createdAt title game { displayName } } } }") % json.dumps(need)
            try:
                r = self.http.post(GQL, json={"query": q}, headers={"Client-ID": GQL_CLIENT_ID})
                r.raise_for_status()
                users = (r.json().get("data") or {}).get("users") or []
                found = {u["login"]: u for u in users if u}
                for x in need:
                    u = found.get(x)
                    info: dict = {"exists": bool(u)}
                    if u:
                        st = u.get("stream")
                        info.update(display=u.get("displayName"), avatar=u.get("profileImageURL"), live=bool(st))
                        if st:
                            since = None
                            try:
                                since = datetime.fromisoformat(st["createdAt"].replace("Z", "+00:00")).timestamp()
                            except (KeyError, TypeError, ValueError):
                                pass
                            info.update(viewers=st.get("viewersCount"), live_since=since, title=st.get("title"),
                                        game=(st.get("game") or {}).get("displayName"))
                    self._public[x] = (now, info)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
                log.warning("Twitch GQL: %s", e)
        return {x: self._public[x][1] for x in logins if x in self._public}

    def top_live(self, game: str | None = None, lang: str | None = None, limit: int = 20, ttl: float = 60) -> list[dict]:
        """Эфиры с наибольшим числом зрителей прямо сейчас (как главная twitch.tv), без ключей.
        game: название игры как на Twitch («Dota 2»); lang: код языка (ru, kk, en). Кэш на минуту."""
        lang = (lang or "").lower() or None
        if lang and not re.fullmatch(r"[a-z]{2}", lang):
            lang = None
        key = (game or "", lang or "")
        cache = getattr(self, "_top", {})
        self._top = cache
        now = time.time()
        if key in cache and cache[key][0] > now - ttl:
            return cache[key][1]
        opts = '{languages: [%s]}' % lang.upper() if lang else "{}"
        node = ("edges { node { title viewersCount broadcaster { login displayName profileImageURL(width: 70) } "
                "game { displayName } previewImageURL(width: 320, height: 180) } }")
        if game:
            q = "query { game(name: %s) { streams(first: %d, options: %s) { %s } } }" % (json.dumps(game), limit, opts, node)
        else:
            q = "query { streams(first: %d, options: %s) { %s } }" % (limit, opts, node)
        out: list[dict] = []
        try:
            r = self.http.post(GQL, json={"query": q}, headers={"Client-ID": GQL_CLIENT_ID})
            r.raise_for_status()
            data = r.json().get("data") or {}
            streams = ((data.get("game") or {}).get("streams") if game else data.get("streams")) or {}
            for e in streams.get("edges") or []:
                n = e.get("node") or {}
                b = n.get("broadcaster") or {}
                if not b.get("login"):
                    continue
                out.append({"platform": "twitch", "name": b["login"], "display": b.get("displayName") or b["login"],
                            "avatar": b.get("profileImageURL"), "title": n.get("title") or "",
                            "viewers": n.get("viewersCount") or 0, "game": (n.get("game") or {}).get("displayName"),
                            "preview": n.get("previewImageURL"), "lang": lang})
            out.sort(key=lambda x: -x["viewers"])
            cache[key] = (now, out)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("Twitch GQL top: %s", e)
            return cache.get(key, (0, []))[1]
        return out

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Стримеры по началу ника, сначала те, кто сейчас в эфире."""
        rows = self._get("/search/channels", {"query": query, "first": limit})
        out = [{"platform": "twitch", "name": r["broadcaster_login"], "title": r.get("display_name") or r["broadcaster_login"],
                "avatar": r.get("thumbnail_url"), "live": bool(r.get("is_live")), "game": r.get("game_name") or None}
               for r in rows]
        out.sort(key=lambda x: not x["live"])
        return out

    def users(self, logins: list[str]) -> dict[str, dict]:
        """Профили (аватарка, имя) по никам. Кэш на сутки, чтобы не тратить лимиты API."""
        now = time.time()
        logins = [x.lower() for x in logins]
        if not self.enabled:
            return {}
        need = [x for x in logins if x not in self._users or self._users[x][0] < now - 86400]
        for i in range(0, len(need), 100):
            part = need[i:i + 100]
            found = {r["login"]: r for r in self._get("/users", [("login", x) for x in part])}
            for x in part:
                r = found.get(x)
                self._users[x] = (now, {"id": r["id"], "title": r["display_name"],
                                        "avatar": r["profile_image_url"]} if r else None)
                if r:
                    self._ids[x] = r["id"]
        return {x: self._users[x][1] for x in logins if x in self._users and self._users[x][1]}

    def avatar(self, login: str) -> str | None:
        u = self.users([login]).get(login.lower())
        return u["avatar"] if u else None

    def recent_clips(self, login: str, since: float) -> int:
        """Сколько клипов зрители сами сделали на канале после момента since."""
        uid = self._ids.get(login.lower()) or (self.users([login]).get(login.lower()) or {}).get("id")
        if not uid:
            return 0
        start = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return len(self._get("/clips", {"broadcaster_id": uid, "started_at": start, "first": 50}))


# Популярные стримеры для быстрого старта (можно поменять список в любой момент)
POPULAR: list[tuple[str, str]] = [
    ("twitch", "buster"), ("twitch", "evelone2004"), ("twitch", "mokrivskyi"), ("twitch", "exileshow"),
    ("twitch", "kaicenat"), ("twitch", "ibai"), ("twitch", "xqc"), ("twitch", "jynxzi"),
    ("kick", "adinross"), ("kick", "xqc"), ("youtube", "@MrBeast"), ("youtube", "@IShowSpeed"),
]
