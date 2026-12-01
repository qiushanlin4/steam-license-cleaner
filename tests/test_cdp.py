from slc import cdp


class _Sess(cdp.Session):
    def __init__(self):  # bypass network
        pass


def test_pick_target_by_title():
    items = [
        {"title": "Login", "url": "about:blank", "webSocketDebuggerUrl": "ws://a"},
        {"title": "SharedJSContext", "url": "https://steamloopback.host/", "webSocketDebuggerUrl": "ws://b"},
    ]
    assert cdp.pick_target(items)["webSocketDebuggerUrl"] == "ws://b"


def test_pick_target_by_url():
    items = [{"title": "", "url": "https://steamloopback.host/index.html"}]
    assert cdp.pick_target(items, "steamloopback")["url"].startswith("https://")


def test_pick_target_missing_lists_alternatives():
    try:
        cdp.pick_target([{"title": "Login"}], "SharedJSContext")
    except cdp.CDPError as exc:
        assert "Login" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected CDPError")


def test_targets_reports_unreachable_port():
    try:
        cdp.targets(port=1, timeout=0.4)
    except cdp.CDPError as exc:
        assert "cef-enable-debugging" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected CDPError")
