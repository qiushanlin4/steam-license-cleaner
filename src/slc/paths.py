"""Filesystem locations used by steam-license-cleaner.

Everything mutable lives under a single data dir so the tool can be uninstalled
by deleting one folder. Override with ``SLC_HOME``.
"""
from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    """Return (and create) the data directory."""
    raw = os.environ.get("SLC_HOME")
    base = Path(raw).expanduser() if raw else Path.home() / ".slc"
    base.mkdir(parents=True, exist_ok=True)
    return base


def data_file(name: str) -> Path:
    return data_dir() / name


def find_steam_dir() -> Path | None:
    """Best-effort Steam install detection."""
    candidates = []
    env = os.environ.get("STEAM_DIR")
    if env:
        candidates.append(Path(env))
    if os.name == "nt":
        for drive in ("C:", "D:", "E:", "F:"):
            candidates.append(Path(f"{drive}/Program Files (x86)/Steam"))
            candidates.append(Path(f"{drive}/Program Files/Steam"))
            candidates.append(Path(f"{drive}/Steam"))
        try:
            import winreg

            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for key in (r"Software\Valve\Steam", r"Software\WOW6432Node\Valve\Steam"):
                    try:
                        with winreg.OpenKey(root, key) as k:
                            val, _ = winreg.QueryValueEx(k, "SteamPath")
                            if val:
                                candidates.insert(0, Path(val))
                    except OSError:
                        pass
        except Exception:
            pass
    else:
        candidates += [Path.home() / ".steam/steam", Path.home() / ".local/share/Steam"]

    for c in candidates:
        try:
            if (c / "steamapps").is_dir():
                return c
        except OSError:
            continue
    return None


def find_userdata_dirs() -> list[Path]:
    """Return every ``userdata/<steamid3>`` directory found under Steam."""
    steam = find_steam_dir()
    if not steam:
        return []
    ud = steam / "userdata"
    if not ud.is_dir():
        return []
    return [p for p in ud.iterdir() if p.is_dir() and p.name.isdigit()]
