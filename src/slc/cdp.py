"""Tiny Chromium DevTools Protocol client.

Only the two calls this project needs are implemented: enumerate page targets
and evaluate JavaScript with ``awaitPromise`` semantics.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

DEFAULT_PORT = 8080


class CDPError(RuntimeError):
    pass


def targets(port: int = DEFAULT_PORT, timeout: float = 8.0) -> list[dict]:
    url = f"http://127.0.0.1:{port}/json/list"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError) as exc:
        raise CDPError(
            f"cannot reach Steam's CEF debugger on 127.0.0.1:{port}. "
            "Start Steam with -cef-enable-debugging (see README)."
        ) from exc


def pick_target(items: list[dict], which: str = "SharedJSContext") -> dict:
    for t in items:
        if which in (t.get("title") or "") or which in (t.get("url") or ""):
            return t
    avail = ", ".join((t.get("title") or t.get("url") or "?") for t in items) or "none"
    raise CDPError(f"no CDP target matching {which!r}; available: {avail}")


class Session:
    """One CDP websocket session bound to a single page target."""

    def __init__(self, port: int = DEFAULT_PORT, which: str = "SharedJSContext", timeout: float = 8.0):
        try:
            import websocket  # websocket-client
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise CDPError("websocket-client is required: pip install websocket-client") from exc

        self._ws_mod = websocket
        target = pick_target(targets(port, timeout), which)
        ws_url = target.get("webSocketDebuggerUrl")
        if not ws_url:
            raise CDPError("target exposes no webSocketDebuggerUrl")
        self.target = target
        self.ws = websocket.create_connection(ws_url, timeout=max(30.0, timeout), suppress_origin=True)
        self._id = 0

    # -- low level ---------------------------------------------------------
    def send(self, method: str, params: dict | None = None, timeout: float = 30.0) -> dict:
        self._id += 1
        mid = self._id
        try:
            self.ws.settimeout(max(10.0, float(timeout) + 5.0))
        except Exception:
            pass
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                msg = json.loads(self.ws.recv())
            except Exception as exc:
                raise CDPError(f"websocket read failed: {exc}") from exc
            if msg.get("id") == mid:
                return msg
        raise CDPError(f"CDP call {method} timed out after {timeout}s")

    def eval(self, expression: str, timeout: float = 30.0):
        """Evaluate ``expression``; promises are awaited. Returns a Python value."""
        res = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
                "userGesture": True,
            },
            timeout,
        ).get("result", {})
        if "exceptionDetails" in res:
            detail = res["exceptionDetails"]
            text = detail.get("exception", {}).get("description") or detail.get("text") or "eval failed"
            raise EvalError(text)
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class EvalError(RuntimeError):
    pass
