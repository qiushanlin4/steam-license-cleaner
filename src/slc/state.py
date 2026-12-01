"""State bookkeeping so long runs survive crashes."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


class Store:
    """A tiny JSON key-value file that writes atomically."""

    def __init__(self, path: str | Path, default: dict | None = None):
        self.path = Path(path)
        self.data: dict = dict(default or {})
        self.load()

    def load(self) -> dict:
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        return self.data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        self.data[key] = value

    def bump(self, key: str, by: int = 1) -> int:
        self.data[key] = int(self.data.get(key, 0)) + by
        return self.data[key]


class EventLog:
    """Append-only JSONL log of every real removal."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def add(self, **fields) -> None:
        fields.setdefault("ts", time.time())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(fields, ensure_ascii=False) + "\n")

    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        out = []
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out
