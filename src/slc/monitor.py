"""Live one-screen dashboard: ``slc monitor``."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import licenses as lic, paths, ui
from .client import ClientBridge, CDPError
from .state import EventLog, Store


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _tail(path: Path, n: int = 3) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [ln.strip() for ln in lines[-n:] if ln.strip()]


def snapshot(port: int = 8080) -> dict:
    """Collect one frame of state without printing anything."""
    st = Store(paths.data_file("state.json"))
    log = EventLog(paths.data_file("removed.jsonl"))
    entries = log.entries()
    scan = _read_json(paths.data_file("scan.json")) or []

    frame = {
        "removed": len([e for e in entries if e.get("how")]),
        "handled": len(st.get("done", {})),
        "rounds": int(st.get("rounds", 0) or 0),
        "candidates": len(scan),
        "to_delete": sum(1 for r in scan if r.get("verdict") == "delete"),
        "licenses_total": None,
        "active": None,
        "inactive": None,
        "rate": 0.0,
        "log": _tail(paths.data_file("removed.jsonl"), 3),
    }

    if entries:
        stamps = [e.get("ts", 0) for e in entries if e.get("how")]
        if len(stamps) >= 2:
            span = max(stamps) - min(stamps)
            if span > 0:
                frame["rate"] = len(stamps) / span

    try:
        with ClientBridge(port=port) as bridge:
            if bridge.is_ready():
                table = bridge.license_table()
                summary = lic.summarize(table)
                frame["active"] = summary.get("Active", 0)
                frame["inactive"] = summary.get("Inactive", 0)
    except (CDPError, OSError):
        pass

    return frame


def render(frame: dict, width: int = 46) -> str:
    lines = []
    lines.append(ui.c(" steam-license-cleaner — monitor ", "bold", "cyan"))
    lines.append(ui.c("=" * width, "dim"))
    lines.append(f"  time            {time.strftime('%H:%M:%S')}")
    lines.append(f"  removed         {frame['removed']}")
    lines.append(f"  handled         {frame['handled']}")
    lines.append(f"  candidates      {frame['candidates']}  (to delete {frame['to_delete']})")
    if frame["active"] is not None:
        lines.append(f"  licenses        active {frame['active']} / inactive {frame['inactive']}")
    if frame["rate"]:
        lines.append(f"  average rate    {frame['rate'] * 3600:.0f} removals/hour")
    total = frame["removed"] + frame["to_delete"]
    if total:
        lines.append("  " + ui.progress(frame["removed"], total, width - 4))
    if frame["log"]:
        lines.append(ui.c("-" * width, "dim"))
        for entry in frame["log"]:
            lines.append("  " + entry[: width - 4])
    return "\n".join(lines)


def run(port: int = 8080, interval: float = 3.0) -> int:
    try:
        while True:
            frame = snapshot(port)
            if os.name == "nt":
                os.system("cls")
            else:
                print("\033[2J\033[H", end="")
            print(render(frame))
            time.sleep(interval)
    except KeyboardInterrupt:
        print()
        return 0
