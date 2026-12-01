"""The two removal channels."""
from __future__ import annotations

import random
import time
from collections import Counter

from . import licenses as lic
from . import paths, ui
from .client import ClientBridge, CDPError
from .store import StoreClient, StoreError

# The web endpoint hands out roughly one removal slot per 11 minutes per
# account; anything faster just burns the slot and extends the cooldown.
WAIT_OK = 660.0
WAIT_RL_MIN = 480.0
WAIT_RL_MAX = 1500.0
WAIT_GONE = 15.0
CONCURRENCY = 20

# EResult values that mean "there is nothing to cancel here".
ALREADY_GONE = {8, 29}


class Channel:
    name = "base"

    def available(self) -> tuple[bool, str]:
        raise NotImplementedError

    def remove(self, package_id: int, app_ids: list[int] | None = None) -> tuple[bool, str]:
        raise NotImplementedError


class ClientChannel(Channel):
    """Fast path: CM service call from inside steamwebhelper.

    Only works for licenses Steam currently marks ``Active``; those are the ones
    bound to an app the account actually holds.
    """

    name = "client"

    def __init__(self, port: int = 8080):
        self.port = port
        self.bridge: ClientBridge | None = None

    def available(self) -> tuple[bool, str]:
        try:
            self.bridge = ClientBridge(port=self.port)
        except CDPError as exc:
            return False, str(exc)
        st = self.bridge.state()
        if st.get("err"):
            return False, str(st["err"])
        if not st.get("logged_on"):
            return False, "Steam client is not logged on"
        if not st.get("shared_conn"):
            return False, "client has no shared connection"
        return True, "ok"

    def license_table(self, dump_path: str | None = None) -> dict:
        if not self.bridge:
            ok, msg = self.available()
            if not ok:
                return {}
        assert self.bridge
        text = self.bridge.licenses_print(dump_path)
        return lic.parse(text)

    def remove_many(self, items: list[tuple[int, list[int]]]) -> dict[int, int]:
        """Cancel ``(package_id, app_ids)`` pairs; returns ``{package_id: eresult}``."""
        if not items:
            return {}
        if not self.bridge:
            ok, msg = self.available()
            if not ok:
                raise CDPError(msg)
        assert self.bridge
        # A package can grant several apps; cancel the first mapped one.
        by_app: dict[int, int] = {}
        for pkg, app_ids in items:
            for app in app_ids:
                by_app.setdefault(app, pkg)
                break
        res = self.bridge.cancel(list(by_app.keys()), width=CONCURRENCY)
        out: dict[int, int] = {}
        for app, eresult in res.items():
            pkg = by_app.get(app)
            if pkg is not None:
                out[pkg] = eresult
        return out

    def close(self) -> None:
        if self.bridge:
            self.bridge.close()
            self.bridge = None


class WebChannel(Channel):
    """Slow path: store page removal. Works for any package with a remove link."""

    name = "web"

    def __init__(self, cookies: str | None = None, session_id: str | None = None):
        self.store = StoreClient(cookie_file=cookies)
        self.session_id = session_id
        self.wait = WAIT_OK
        self.stats: Counter = Counter()

    def available(self) -> tuple[bool, str]:
        try:
            if not self.store.is_logged_in():
                return False, "not logged in (no license table) — supply cookies"
        except StoreError as exc:
            return False, str(exc)
        return True, "ok"

    def scan(self) -> dict:
        data = self.store.scan()
        if data.get("session_id"):
            self.session_id = data["session_id"]
        return data

    def remove(self, package_id: int, app_ids: list[int] | None = None) -> tuple[bool, str]:
        try:
            code = self.store.remove(package_id, self.session_id)
        except StoreError as exc:
            return False, f"error: {exc}"
        self.stats[str(code)] += 1
        if code == 1:
            self.wait = WAIT_OK
            return True, "removed"
        if code in ALREADY_GONE:
            self.wait = WAIT_GONE
            return True, "already gone"
        if code == 84:
            self.wait = min(max(self.wait * 1.15, WAIT_RL_MIN), WAIT_RL_MAX)
            return False, "rate limited"
        self.wait = WAIT_RL_MIN
        return False, f"unexpected code {code}"

    def sleep(self) -> None:
        time.sleep(self.wait + random.uniform(0, 20))


def pick(candidates, done: set[int]):
    """Prefer non-demo packages, then earliest first."""
    pool = [c for c in candidates if c.package_id not in done]
    pool.sort(key=lambda c: (0 if "demo" not in c.name.lower() else 1, c.package_id))
    return pool[0] if pool else None
