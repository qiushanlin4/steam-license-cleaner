"""Steam Store account pages: read the license list, remove a license.

The web endpoint is heavily rate limited per account (roughly one successful
removal per ~11 minutes, and every attempt inside the cooldown both fails and
extends it), so this module is deliberately serial and single-shot per call.
"""
from __future__ import annotations

import http.cookiejar
import json
import re
import time
import urllib.parse
import urllib.request

LICENSES_URL = "https://store.steampowered.com/account/licenses/?l=english"
REMOVE_URL = "https://store.steampowered.com/account/removelicense"
LOGIN_URL = "https://store.steampowered.com/login/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

ROW = re.compile(
    r'<td[^>]*class="license_date_col"[^>]*>(.*?)</td>\s*'
    r"<td[^>]*>(.*?)</td>\s*"
    r'<td[^>]*class="license_acquisition_col"[^>]*>(.*?)</td>',
    re.S,
)
REMOVE_LINK = re.compile(r"RemoveFreeLicense\(\s*(\d+)\s*,\s*'([^']*)'\s*\)")
TAG = re.compile(r"<[^>]+>")
TOTAL = re.compile(
    r"(?:Showing|显示)[^0-9]*[\d,]+\s*[-–]\s*[\d,]+[^0-9]{0,16}?([\d,]+)",
    re.I,
)
NEXT = re.compile(r'license_paginator_next"\s+href="\?([^"]+)"')
SESSION_ID = re.compile(r'sessionid\s*:\s*"([0-9a-f]+)"')


class StoreError(RuntimeError):
    pass


def _clean(html: str) -> str:
    text = " ".join(TAG.sub(" ", html or "").split())
    for junk in ("Remove", "移除"):
        if text.startswith(junk):
            text = text[len(junk):].strip()
    return text


class StoreClient:
    """A cookie-backed session against store.steampowered.com."""

    def __init__(self, cookie_file: str | None = None, timeout: float = 40.0):
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", UA)]
        if cookie_file:
            self.load_cookies(cookie_file)

    # -- cookies -----------------------------------------------------------
    def load_cookies(self, path: str) -> None:
        """Load cookies exported as a JSON list of ``{name, value, domain, path}``."""
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            data = data.get("cookies") or []
        for c in data:
            if not isinstance(c, dict) or "name" not in c:
                continue
            self.jar.set_cookie(
                http.cookiejar.Cookie(
                    version=0,
                    name=c["name"],
                    value=c["value"],
                    port=None,
                    port_specified=False,
                    domain=c.get("domain", ".steampowered.com"),
                    domain_specified=True,
                    domain_initial_dot=str(c.get("domain", "")).startswith("."),
                    path=c.get("path", "/"),
                    path_specified=True,
                    secure=bool(c.get("secure", True)),
                    expires=c.get("expires"),
                    discard=False,
                    comment=None,
                    comment_url=None,
                    rest={},
                )
            )

    def save_cookies(self, path: str) -> None:
        out = [
            {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
            for c in self.jar
        ]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)

    # -- pages -------------------------------------------------------------
    def _get(self, url: str) -> str:
        try:
            with self.opener.open(url, timeout=self.timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as exc:
            raise StoreError(f"GET {url} failed: {exc}") from exc

    def is_logged_in(self) -> bool:
        page = self._get(LICENSES_URL)
        return "account_table" in page

    def fetch_page(self, query: str | None = None) -> str:
        url = LICENSES_URL + (("&" + query) if query else "")
        return self._get(url)

    def scan(self, max_pages: int = 400, pause: float = 0.3) -> dict:
        """Walk every license page. Returns a dict with total/rows/sessionid."""
        rows: list[dict] = []
        query: str | None = None
        total: int | None = None
        session_id: str | None = None
        pages = 0
        while pages < max_pages:
            page = self.fetch_page(query)
            pages += 1
            if total is None:
                m = TOTAL.search(page)
                if m:
                    value = next((g for g in m.groups() if g), None)
                    if value:
                        total = int(value.replace(",", ""))
            if session_id is None:
                s = SESSION_ID.search(page)
                if s:
                    session_id = s.group(1)
            if "account_table" not in page:
                raise StoreError("not logged in (no license table) — pass --cookies")
            for date, mid, acq in ROW.findall(page):
                rm = REMOVE_LINK.search(mid)
                rows.append(
                    {
                        "package_id": int(rm.group(1)) if rm else None,
                        "name": _clean(mid),
                        "acquired": _clean(date),
                        "source": _clean(acq),
                    }
                )
            nxt = NEXT.search(page)
            if not nxt:
                break
            query = nxt.group(1).replace("&amp;", "&")
            time.sleep(pause)
        removable = [r for r in rows if r["package_id"]]
        return {
            "total": total,
            "pages": pages,
            "rows": rows,
            "removable": removable,
            "session_id": session_id,
            "scanned_at": time.time(),
        }

    # -- removal -----------------------------------------------------------
    def remove(self, package_id: int, session_id: str | None = None) -> int | None:
        """POST ``removelicense`` once. Returns Steam's ``success`` code.

        ``1``  removed
        ``8``/``29``  already gone (or duplicate request)
        ``84`` rate limited — do not retry immediately
        """
        if session_id is None:
            page = self.fetch_page()
            m = SESSION_ID.search(page)
            if not m:
                raise StoreError("sessionid not found on the license page")
            session_id = m.group(1)
        body = urllib.parse.urlencode({"sessionid": session_id, "packageid": int(package_id)}).encode()
        req = urllib.request.Request(
            REMOVE_URL,
            data=body,
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "User-Agent": UA,
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Referer": LICENSES_URL,
            },
        )
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                payload = json.loads(r.read().decode() or "{}")
            return payload.get("success")
        except Exception as exc:
            raise StoreError(f"remove({package_id}) failed: {exc}") from exc
