"""Parse Steam's ``licenses_print`` console output."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_STATE = re.compile(r"- State\s*:\s*(.+?)\s*(?:-\s*Purchased|$)", re.M)
_APPS = re.compile(r"- Apps\s*:\s*([\d,\s]*)")
_PURCHASED = re.compile(r"- Purchased\s*:\s*(.+?)(?:\n|$)")

# ``licenses_print`` duplicates each token as it streams, so "InactiveInactive"
# shows up verbatim. Collapse the doubled form.
_DOUBLED = ("Inactive", "Active", "Borrowed", "Family Group", "Complimentary", "Retail")


def _undouble(text: str) -> str:
    for word in _DOUBLED:
        doubled = word + word
        while doubled in text:
            text = text.replace(doubled, word)
    return text


def split_blocks(text: str) -> list[tuple[int, str]]:
    """Split the spew into ``(package_id, body)`` pairs."""
    blocks: list[tuple[int, str]] = []
    for part in re.split(r"(?=License packageID \d+:)", text):
        m = re.match(r"License packageID (\d+):", part)
        if m:
            blocks.append((int(m.group(1)), part))
    return blocks


@dataclass
class LicenseInfo:
    package_id: int
    state: str = "?"
    flags: int = 0
    apps: list[int] = field(default_factory=list)
    purchased: str = ""

    @property
    def is_active(self) -> bool:
        return self.state.startswith("Active")


_FLAGS = re.compile(r"\(flags\s+(0x[0-9a-fA-F]+|\d+)\)")


def _split_state(raw: str) -> tuple[str, int]:
    """``Active, Borrowed (flags 0x4200)`` -> ``("Active, Borrowed", 0x4200)``."""
    flags = 0
    m = _FLAGS.search(raw)
    if m:
        try:
            flags = int(m.group(1), 0)
        except ValueError:
            flags = 0
        raw = raw[: m.start()]
    return raw.strip(" ,"), flags


def parse(text: str) -> dict[int, LicenseInfo]:
    out: dict[int, LicenseInfo] = {}
    for pkg, body in split_blocks(text):
        flat = _undouble(body)
        state_m = _STATE.search(flat)
        apps_m = _APPS.search(flat)
        bought_m = _PURCHASED.search(flat)
        state, flags = _split_state(state_m.group(1) if state_m else "?")
        out[pkg] = LicenseInfo(
            package_id=pkg,
            state=state,
            flags=flags,
            apps=sorted({int(x) for x in re.findall(r"\d+", apps_m.group(1))}) if apps_m else [],
            purchased=(_undouble(bought_m.group(1).strip()) if bought_m else ""),
        )
    return out


def summarize(table: dict[int, LicenseInfo]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for info in table.values():
        key = "Active" if info.is_active else (info.state or "?")
        counts[key] = counts.get(key, 0) + 1
    return counts
