from slc import channels, profile


class FakeBridge:
    def __init__(self, results):
        self.results = results
        self.calls = []

    def cancel(self, appids, width=20):
        self.calls.append((list(appids), width))
        return {a: self.results.get(a, 1) for a in appids}


def test_client_channel_maps_appid_results_back_to_packages():
    ch = channels.ClientChannel()
    ch.bridge = FakeBridge({449694: 1, 2828500: 8})
    ch.bridge.resolve_modules = lambda: (1, 2)

    out = ch.remove_many([(449694, [449694]), (1009565, [2828500])])
    assert out == {449694: 1, 1009565: 8}
    assert ch.bridge.calls[0][0] == [449694, 2828500]


def test_client_channel_uses_first_app_id():
    ch = channels.ClientChannel()
    ch.bridge = FakeBridge({})
    out = ch.remove_many([(1, [10, 11]), (2, [20])])
    assert ch.bridge.calls[0][0] == [10, 20]
    assert out == {1: 1, 2: 1}


def test_client_channel_skips_packages_without_app_ids():
    ch = channels.ClientChannel()
    ch.bridge = FakeBridge({})
    out = ch.remove_many([(1, []), (2, [20])])
    assert out == {2: 1}


def test_client_channel_empty_input():
    ch = channels.ClientChannel()
    ch.bridge = FakeBridge({})
    assert ch.remove_many([]) == {}


class FakeStore:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = []

    def remove(self, pkg, sid=None):
        self.calls.append(pkg)
        return self.codes.pop(0)


def _web(codes):
    ch = channels.WebChannel.__new__(channels.WebChannel)
    ch.store = FakeStore(codes)
    ch.session_id = "x"
    ch.wait = channels.WAIT_OK
    from collections import Counter

    ch.stats = Counter()
    return ch


def test_web_channel_success_resets_wait():
    ch = _web([1])
    ch.wait = 999
    ok, msg = ch.remove(1)
    assert (ok, msg) == (True, "removed")
    assert ch.wait == channels.WAIT_OK


def test_web_channel_rate_limit_grows_wait():
    ch = _web([84])
    before = ch.wait
    ok, msg = ch.remove(1)
    assert not ok and msg == "rate limited"
    assert ch.wait > before
    assert ch.wait <= channels.WAIT_RL_MAX


def test_web_channel_already_gone_is_treated_as_done():
    ch = _web([29])
    ok, msg = ch.remove(1)
    assert ok and msg == "already gone"


def test_web_channel_unexpected_code():
    ch = _web([2])
    ok, msg = ch.remove(1)
    assert not ok and "unexpected code 2" in msg


def _cands(*spec):
    return [profile.Candidate(package_id=p, name=n, app_ids=a) for p, n, a in spec]


def test_pick_prefers_non_demo():
    cands = _cands((1, "AAA Demo", []), (2, "BBB", []))
    assert channels.pick(cands, set()).package_id == 2


def test_pick_skips_done():
    cands = _cands((1, "AAA", []), (2, "BBB", []))
    assert channels.pick(cands, {1}).package_id == 2


def test_pick_none_when_exhausted():
    assert channels.pick(_cands((1, "AAA", [])), {1}) is None
