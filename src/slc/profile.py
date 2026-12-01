"""Decide what to keep and what to delete.

The rule the whole tool is built around: a license is a deletion candidate only
if (a) the store page offers a "remove" link for it and (b) the player has zero
recorded playtime for the app it grants.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import vdf

# Suffixes that appear on giveaway packages but not on the store page title.
_NOISE = [
    r"\s*[-–:.,]?\s*free\s*weekend.*$",
    r"\s*[-–:.,]?\s*free\s*to\s*play.*$",
    r"\s*[-–:.,]?\s*f2p.*$",
    r"\s*[-–]\s*free\s*$",
    r"\s*\(\s*demo\s*\)\s*$",
    r"\s*demo\s*$",
    r"\s*prologue\s*$",
    r"\s*playtest\s*$",
    r"\s*[-–]\s*beta\s*$",
    r"\s*betatest\s*$",
    r"\s*trial\s*$",
    r"\s*fod\s*$",
    r"\s*soundtrack\s*$",
    r"\s*\(\s*free content\s*\)\s*$",
]
_NOISE_RE = [re.compile(p, re.I) for p in _NOISE]


def normalize(name: str) -> str:
    """Lowercase, punctuation-stripped, edition-suffix-free key for matching."""
    s = (name or "").lower().strip()
    s = s.replace("&amp;", "&")
    for rx in _NOISE_RE:
        s = rx.sub("", s)
    s = re.sub(r"[\u2122\u00ae\u00a9]", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return " ".join(s.split())


@dataclass
class Candidate:
    package_id: int
    name: str
    source: str = ""
    acquired: str = ""
    app_ids: list[int] = field(default_factory=list)
    license_state: str = ""
    verdict: str = "delete"  # delete | keep | unknown

    def key(self) -> str:
        return str(self.package_id)


def load_playtime(steam_dir: str | Path, steamid64: str | int | None = None) -> dict[int, int]:
    """Return ``{appid: minutes}`` for the newest (or the given) account."""
    account = vdf.steamid64_to_accountid3(steamid64) if steamid64 else None
    dirs = []
    steam_dir = Path(steam_dir)
    ud = steam_dir / "userdata"
    if ud.is_dir():
        for p in ud.iterdir():
            if p.is_dir() and p.name.isdigit():
                cfg = p / "config" / "localconfig.vdf"
                if cfg.is_file():
                    dirs.append((cfg.stat().st_mtime, p.name))
    if account:
        dirs = [d for d in dirs if d[1] == account] or dirs
    dirs.sort(reverse=True)
    for _, name in dirs:
        table = vdf.playtime_for_user(steam_dir, name)
        if table:
            return table
    return {}


def build_candidates(
    scan: dict,
    stayed: set[int],
    license_table: dict | None = None,
    keep_app_ids: set[int] | None = None,
    keep_names: set[str] | None = None,
) -> list[Candidate]:
    """Classify every removable package from a store scan.

    ``stayed`` is the set of app ids with non-zero playtime.
    ``license_table`` maps package id -> :class:`slc.licenses.LicenseInfo`.
    """
    keep_app_ids = keep_app_ids or set()
    keep_name_keys = {normalize(n) for n in (keep_names or set())}
    table = license_table or {}
    out: list[Candidate] = []

    for row in scan.get("removable", []):
        pkg = row["package_id"]
        info = table.get(pkg)
        cand = Candidate(
            package_id=pkg,
            name=row["name"],
            source=row.get("source", ""),
            acquired=row.get("acquired", ""),
            app_ids=list(getattr(info, "apps", []) or []),
            license_state=getattr(info, "state", "") if info else "",
        )
        if normalize(cand.name) in keep_name_keys:
            cand.verdict = "keep"
        elif any(a in stayed for a in cand.app_ids):
            cand.verdict = "keep"
        elif any(a in keep_app_ids for a in cand.app_ids):
            cand.verdict = "keep"
        out.append(cand)
    return out


def counts(cands: list[Candidate]) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in cands:
        out[c.verdict] = out.get(c.verdict, 0) + 1
    return out


def dump(cands: list[Candidate], path: str | Path) -> None:
    Path(path).write_text(
        json.dumps([asdict(c) for c in cands], ensure_ascii=False, indent=1),
        encoding="utf-8",
    )


def to_csv(cands: list[Candidate], path: str | Path) -> None:
    import csv

    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["package_id", "name", "acquired", "source", "license_state", "app_ids", "verdict"]
        )
        for c in cands:
            w.writerow(
                [
                    c.package_id,
                    c.name,
                    c.acquired,
                    c.source,
                    c.license_state,
                    " ".join(str(a) for a in c.app_ids),
                    c.verdict,
                ]
            )
