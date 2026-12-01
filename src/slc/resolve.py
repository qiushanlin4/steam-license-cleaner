"""Resolve app ids to names via the public store API (with an on-disk cache).

Why this exists: ``localconfig.vdf`` records playtime per **app id**, while the
license page lists **package names**. When the client's license table is
available the package's app ids bridge the two directly; when it is not (client
closed, not logged on) names are the only bridge left, so every played app id
needs a name.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import paths

API = "https://store.steampowered.com/api/appdetails/?appids={appid}&filters=basic&cc=us&l=english"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) steam-license-cleaner"


def _cache_path():
    return paths.data_file("app_names.json")


def load_cache() -> dict[int, str]:
    p = _cache_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return {int(k): v for k, v in raw.items()}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def save_cache(cache: dict[int, str]) -> None:
    p = _cache_path()
    p.write_text(json.dumps({str(k): v for k, v in cache.items()}, ensure_ascii=False), encoding="utf-8")


def _one(appid: int, timeout: float = 20.0) -> tuple[int, str | None]:
    url = API.format(appid=appid)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        entry = data.get(str(appid)) or {}
        if entry.get("success"):
            return appid, (entry.get("data") or {}).get("name")
    except Exception:
        pass
    return appid, None


def names_for(appids, workers: int = 12, pause: float = 0.0) -> dict[int, str]:
    """Return ``{appid: name}``, hitting the network only for cache misses."""
    cache = load_cache()
    missing = [a for a in dict.fromkeys(int(x) for x in appids) if a not in cache]
    if not missing:
        return {a: cache[a] for a in appids if a in cache}

    found: dict[int, str] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for appid, name in pool.map(_one, missing):
            if name:
                found[appid] = name
                cache[appid] = name
            else:
                cache[appid] = ""  # negative cache so we do not ask again
            if pause:
                time.sleep(pause)

    save_cache(cache)
    return {a: cache[a] for a in appids if cache.get(a)}


def played_names(playtime: dict[int, int]) -> set[str]:
    """Normalized names of every app with recorded playtime."""
    from .profile import normalize

    resolved = names_for(playtime.keys())
    return {normalize(n) for n in resolved.values() if n}


def search_app(name: str, timeout: float = 20.0) -> list[dict]:
    """Store search: ``[{"id": 440, "name": "Team Fortress 2", ...}]``."""
    url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode(
        {"term": name, "l": "english", "cc": "us"}
    )
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        return data.get("items") or []
    except Exception:
        return []
