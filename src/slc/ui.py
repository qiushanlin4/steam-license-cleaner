"""Console output helpers."""
from __future__ import annotations

import os
import sys

ESC = "\x1b["


def _use_color() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def setup_console() -> None:
    """Make the console UTF-8 so game titles survive the round trip.

    Windows terminals default to a legacy code page (GBK/CP437); every CJK title
    would be replaced by ``?``. Switch the console to 65001 and rebind stdout.
    """
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if (stream.encoding or "").lower().replace("-", "") != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

_CODES = {
    "dim": "\033[90m",
    "red": "\033[91m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "blue": "\033[94m",
    "magenta": "\033[95m",
    "cyan": "\033[96m",
    "bold": "\033[1m",
    "reset": "\033[0m",
}


def c(text: str, *styles: str) -> str:
    if not _use_color():
        return text
    prefix = "".join(_CODES.get(s, "") for s in styles)
    return f"{prefix}{text}{_CODES['reset']}"


def ok(msg: str) -> None:
    print(f"{c('OK  ', 'green', 'bold')} {plain(msg)}")


def warn(msg: str) -> None:
    print(f"{c('WARN', 'yellow', 'bold')} {plain(msg)}")


def err(msg: str) -> None:
    print(f"{c('ERR ', 'red', 'bold')} {plain(msg)}", file=sys.stderr)


def _safe(text: str) -> str:
    """Drop characters the active console encoding cannot represent."""
    enc = (sys.stdout.encoding or "utf-8").lower()
    if enc.replace("-", "") in ("utf8", "utf16", "utf32"):
        return text
    try:
        return text.encode(enc, "replace").decode(enc)
    except (LookupError, UnicodeError):
        return text.encode("ascii", "replace").decode("ascii")


def plain(text: str) -> str:
    return _safe(str(text))


def info(msg: str) -> None:
    print(c(_safe("  - ") + msg, "dim"))


def rule(char: str = "-", width: int = 64) -> None:
    print(c(char * width, "dim"))


def table(rows: list[tuple[str, object]], indent: int = 2) -> None:
    if not rows:
        return
    pad = " " * indent
    width = max(len(str(k)) for k, _ in rows)
    for key, value in rows:
        print(f"{pad}{c(str(key).ljust(width), 'dim')}  {plain(value)}")


def progress(done: int, total: int, width: int = 40) -> str:
    if total <= 0:
        return ""
    pct = min(1.0, done / total)
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct * 100:5.1f}%  {done}/{total}"
