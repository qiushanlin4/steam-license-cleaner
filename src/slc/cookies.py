"""Grab store session cookies straight out of the running Steam client.

``slc scan``/``slc delete`` need a logged-in store session for the slow channel.
Rather than asking people to export cookies by hand, read them from the client's
own CEF session — they are already there.
"""
from __future__ import annotations

import json

from .cdp import CDPError, Session

URLS = [
    "https://store.steampowered.com/",
    "https://store.steampowered.com/account/licenses/",
    "https://steamcommunity.com/",
    "https://login.steampowered.com/",
]

_KEEP = ("sessionid", "steamLoginSecure", "steamRefresh_steam", "browserid", "steamCountry", "timezone")


def fetch(port: int = 8080) -> list[dict]:
    """Return a cookie list in the shape :class:`slc.store.StoreClient` accepts."""
    with Session(port=port, which="SharedJSContext") as sess:
        res = sess.send("Network.getCookies", {"urls": URLS}, timeout=20)
    cookies = res.get("result", {}).get("cookies") or []
    if not cookies:
        raise CDPError("the client returned no cookies — is Steam logged in?")
    out = []
    for c in cookies:
        name = c.get("name", "")
        if not name:
            continue
        out.append(
            {
                "name": name,
                "value": c.get("value", ""),
                "domain": c.get("domain", ".steampowered.com"),
                "path": c.get("path", "/"),
                "secure": bool(c.get("secure", True)),
                "expires": c.get("expires"),
                # keep everything; the filter below only decides what to warn about
                "_tracked": any(k in name for k in _KEEP),
            }
        )
    return out


def save(cookies: list[dict], path: str) -> None:
    clean = [{k: v for k, v in c.items() if not k.startswith("_")} for c in cookies]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, ensure_ascii=False, indent=1)


def counts(cookies: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in cookies:
        dom = c.get("domain", "?")
        out[dom] = out.get(dom, 0) + 1
    return out
