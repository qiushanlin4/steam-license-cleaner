"""Read and write Steam's VDF files (KeyValues text format)."""
from __future__ import annotations

import re
from pathlib import Path

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|(\S+)')


def loads(text: str) -> dict:
    """Parse VDF text into nested dicts. Values stay strings."""
    tokens: list[str] = []
    for quoted, brace, bare in _TOKEN.findall(text):
        if quoted:
            tokens.append(quoted.replace('\\"', '"').replace("\\\\", "\\"))
        elif brace:
            tokens.append(brace)
        elif bare:
            tokens.append(bare)

    pos = 0

    def parse_block() -> dict:
        nonlocal pos
        block: dict = {}
        while pos < len(tokens):
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                break
            key = tok
            pos += 1
            if pos >= len(tokens):
                break
            if tokens[pos] == "{":
                pos += 1
                block[key] = parse_block()
            elif tokens[pos] == "}":
                pos += 1
                block[key] = ""
                break
            else:
                block[key] = tokens[pos]
                pos += 1
        return block

    while pos < len(tokens) and tokens[pos] == "{":
        pos += 1
    return parse_block()


def load(path: str | Path) -> dict:
    return loads(Path(path).read_text(encoding="utf-8", errors="replace"))


def dumps(obj: dict, indent: int = 0) -> str:
    pad = "\t" * indent
    lines: list[str] = []
    for key, value in obj.items():
        if isinstance(value, dict):
            lines.append(f'{pad}"{key}"')
            lines.append(f"{pad}{{")
            lines.append(dumps(value, indent + 1))
            lines.append(f"{pad}}}")
        else:
            lines.append(f'{pad}"{key}"\t\t"{value}"')
    return "\n".join(lines)


def login_users(steam_dir: str | Path) -> dict:
    """Return ``{account_name: {persona, steamid, auto_login}}``."""
    path = Path(steam_dir) / "config" / "loginusers.vdf"
    if not path.is_file():
        return {}
    try:
        raw = load(path)
    except Exception:
        return {}
    users = raw.get("users") or raw.get("Users") or {}
    out: dict = {}
    for steamid, info in users.items():
        if not isinstance(info, dict):
            continue
        out[info.get("AccountName", steamid)] = {
            "steamid64": steamid,
            "persona": info.get("PersonaName", ""),
            "auto_login": str(info.get("AutoLogin", "0")) == "1",
            "most_recent": str(info.get("MostRecent", "0")) == "1",
        }
    return out


def playtime_for_user(steam_dir: str | Path, account_id3: str) -> dict[int, int]:
    """Return ``{appid: minutes_played}`` from a user's ``localconfig.vdf``.

    ``account_id3`` is the folder name under ``userdata`` (the low 32 bits of the
    SteamID64), e.g. ``1044006600``.
    """
    path = Path(steam_dir) / "userdata" / str(account_id3) / "config" / "localconfig.vdf"
    if not path.is_file():
        return {}
    txt = path.read_text(encoding="utf-8", errors="replace")
    out: dict[int, int] = {}
    # "appid" { ... "Playtime" "123" ... }
    for block in re.finditer(r'"(\d+)"\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}', txt):
        appid = int(block.group(1))
        m = re.search(r'"Playtime"\s*"(\d+)"', block.group(2))
        if m:
            out[appid] = int(m.group(1))
    return out


def steamid64_to_accountid3(steamid64: str | int) -> str:
    """SteamID64 -> the 32-bit account id used for ``userdata`` folders."""
    return str(int(steamid64) & 0xFFFFFFFF)
