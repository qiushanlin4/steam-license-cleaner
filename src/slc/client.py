"""Steam CM service calls executed inside the running client's CEF context.

Steam's deletion path is ``UserAccount.CancelLicenseForApp#1``. It is not a
public WebAPI endpoint (every ``*.steampowered.com`` guess 404s); the desktop
client talks to it over its own CM connection, so the only reliable way to
invoke it is from inside ``steamwebhelper``'s ``SharedJSContext``.

Two webpack module ids are involved and they are **not** stable across Steam
builds, so :func:`resolve_modules` probes for them by shape instead of trusting
the numbers recorded here:

* ``37178`` exposes ``Kr`` (the request message type) and ``wf`` (the service).
* ``98237`` exposes ``w.Init`` (the protobuf message factory).
"""
from __future__ import annotations

import json
import time

from .cdp import CDPError, EvalError, Session

# Module ids seen on Steam client 2024-11 / CEF Chrome 126. Used as fast hints.
HINT_SERVICE_MODULE = 37178
HINT_PROTO_MODULE = 98237

_BOOTSTRAP = r"""
if (!window.__slc_wreq) {
  try { window.webpackChunksteamui.push([['__slc__'], {}, function (r) { window.__slc_wreq = r; }]); }
  catch (e) { /* already installed by a previous run */ }
  window.__slc_wreq = window.__slc_wreq || null;
}
"""

_RESOLVE = r"""
(function () {
  if (!window.__slc_wreq) { return JSON.stringify({ err: 'webpack require unavailable' }); }
  var req = window.__slc_wreq;
  var out = { service: null, proto: null };
  for (var id in req.m) {
    var m;
    try { m = req(id); } catch (e) { continue; }
    if (!m || typeof m !== 'object') { continue; }
    if (!out.service && m.Kr && m.wf && typeof m.wf.CancelLicenseForApp === 'function') {
      out.service = String(id);
    }
    if (!out.proto && m.w && typeof m.w.Init === 'function') {
      out.proto = String(id);
    }
    if (out.service && out.proto) { break; }
  }
  return JSON.stringify(out);
})()
"""

_INSTALL = r"""
(function () {
  var req = window.__slc_wreq;
  var svc = req(__SERVICE_ID__);
  var proto = req(__PROTO_ID__);
  window.__slc_del = function (appid) {
    try {
      var q = proto.w.Init(svc.Kr);
      q.Body().set_appid(appid);
      return svc.wf.CancelLicenseForApp(window.cm.GetServiceTransport(), q)
        .then(function (r) { return { appid: appid, eresult: r.GetEResult() }; })
        .catch(function (e) { return { appid: appid, eresult: -2, msg: String(e) }; });
    } catch (e) {
      return Promise.resolve({ appid: appid, eresult: -2, msg: String(e) });
    }
  };
  return 'ok';
})()
"""

_STATE = r"""
(function () {
  try {
    return JSON.stringify({
      logged_on: !!window.cm.m_bLoggedOn,
      shared_conn: !!window.cm.m_hSharedConnection,
      installed: typeof window.__slc_del === 'function'
    });
  } catch (e) { return JSON.stringify({ err: String(e) }); }
})()
"""

_LICENSES_PRINT = r"""
(async function () {
  window.__slc_spew = [];
  window.__slc_last = Date.now();
  try {
    SteamClient.Console.RegisterForSpewOutput(function (x) {
      if (x && typeof x.spew === 'string') {
        window.__slc_spew.push(x.spew);
        window.__slc_last = Date.now();
      }
    });
  } catch (e) { return JSON.stringify({ err: String(e) }); }
  SteamClient.Console.ExecCommand('licenses_print');
  var t0 = Date.now();
  while (Date.now() - t0 < 90000) {
    await new Promise(function (r) { setTimeout(r, 400); });
    if (window.__slc_spew.length && Date.now() - window.__slc_last > 3500) { break; }
  }
  return JSON.stringify({ chunks: window.__slc_spew.length });
})()
"""


class ClientBridge:
    """High level facade over the client's CEF context."""

    def __init__(self, port: int = 8080, timeout: float = 20.0):
        self.session = Session(port=port, timeout=timeout)
        self._service_id: int | None = None
        self._proto_id: int | None = None

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "ClientBridge":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- module discovery --------------------------------------------------
    def resolve_modules(self) -> tuple[int, int]:
        """Locate the service and protobuf webpack modules by capability."""
        if self._service_id is not None:
            return self._service_id, self._proto_id  # type: ignore[return-value]

        self.session.eval(_BOOTSTRAP, 20)
        # Fast path: the hinted ids still work on this build.
        for svc_id, proto_id in ((HINT_SERVICE_MODULE, HINT_PROTO_MODULE), (None, None)):
            try:
                if svc_id is None:
                    raw = self.session.eval(_RESOLVE, 90)
                    found = json.loads(raw) if isinstance(raw, str) else {}
                    if found.get("err"):
                        raise CDPError(found["err"])
                    svc_id = int(found["service"]) if found.get("service") else None
                    proto_id = int(found["proto"]) if found.get("proto") else None
                    if svc_id is None or proto_id is None:
                        raise CDPError(
                            "could not locate the CancelLicenseForApp service modules "
                            "in this Steam build"
                        )
                self.session.eval(
                    _INSTALL.replace("__SERVICE_ID__", str(svc_id)).replace(
                        "__PROTO_ID__", str(proto_id)
                    ),
                    20,
                )
                self._service_id, self._proto_id = svc_id, proto_id
                return svc_id, proto_id
            except (EvalError, CDPError):
                continue
        raise CDPError("client bridge could not be installed")

    # -- status ------------------------------------------------------------
    def state(self) -> dict:
        raw = self.session.eval(_STATE, 20)
        try:
            return json.loads(raw) if isinstance(raw, str) else {"err": str(raw)}
        except json.JSONDecodeError:
            return {"err": str(raw)}

    def is_ready(self) -> bool:
        st = self.state()
        return bool(st.get("logged_on") and st.get("shared_conn"))

    # -- license table -----------------------------------------------------
    def licenses_print(self, raw_dump: str | None = None) -> str:
        """Run ``licenses_print`` and return the de-duplicated console text."""
        self.session.eval(_LICENSES_PRINT, 150)
        chunks = self.session.eval("window.__slc_spew", 90) or []
        text_parts: list[str] = []
        prev = None
        for c in chunks:
            if c != prev:
                text_parts.append(c)
            prev = c
        text = "".join(text_parts)
        if raw_dump:
            with open(raw_dump, "w", encoding="utf-8") as fh:
                fh.write(text)
        return text

    # -- deletion ----------------------------------------------------------
    def cancel(self, appids: list[int], width: int = 20, timeout: float | None = None) -> dict[int, int]:
        """Cancel each appid's license. Returns ``{appid: eresult}``."""
        if not appids:
            return {}
        self.resolve_modules()
        arr = ",".join(str(int(a)) for a in appids)
        js = (
            "(async function () {"
            f"const L=[{arr}];"
            "const out=[];"
            f"for (let i=0;i<L.length;i+={width}) {{"
            f"const b=L.slice(i,i+{width});"
            "out.push.apply(out, await Promise.all(b.map(function(x){return window.__slc_del(x);})));"
            "}"
            "return JSON.stringify(out);"
            "})()"
        )
        budget = timeout if timeout is not None else max(60.0, len(appids) * 1.5)
        raw = self.session.eval(js, budget)
        if not isinstance(raw, str):
            raise CDPError(f"unexpected cancel response: {raw!r}")
        return {int(item["appid"]): int(item["eresult"]) for item in json.loads(raw)}


def wait_for_ready(port: int = 8080, timeout: float = 300.0, poll: float = 2.0) -> bool:
    """Block until the client reports a live CM connection."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with ClientBridge(port=port) as bridge:
                if bridge.is_ready():
                    return True
        except CDPError:
            pass
        time.sleep(poll)
    return False
