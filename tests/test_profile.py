from slc import profile


def test_normalize_strips_edition_suffixes():
    assert profile.normalize("Burglin' Gnomes Demo") == "burglin gnomes"
    assert profile.normalize("Politon: Prologue") == "politon"
    assert profile.normalize("Helltaker\u2122") == "helltaker"
    assert profile.normalize("Sky: Children of the Light") == "sky children of the light"


def test_normalize_keeps_cjk():
    assert profile.normalize("灵异校园：JK少女") == "灵异校园 jk少女"


def test_normalize_free_weekend_and_free_tag():
    assert profile.normalize("R.E.P.O. Free Weekend - Oct 2025") == "r e p o"
    assert profile.normalize("Thunder Tier One - Free") == "thunder tier one"
    assert profile.normalize("Counter-Strike 2 (Free Content)") == "counter strike 2"


def test_normalize_is_idempotent():
    once = profile.normalize("Some Game Demo")
    assert profile.normalize(once) == once


def _scan(*rows):
    return {
        "total": len(rows),
        "removable": [
            {"package_id": pkg, "name": name, "acquired": "2024-01-01", "source": "Complimentary"}
            for pkg, name in rows
        ],
    }


class FakeInfo:
    def __init__(self, apps, state="Inactive"):
        self.apps = apps
        self.state = state


def test_verdict_keep_on_playtime():
    scan = _scan((100, "Helltaker"), (200, "Some Demo"))
    table = {100: FakeInfo([449694]), 200: FakeInfo([999999])}
    cands = profile.build_candidates(scan, stayed={449694}, license_table=table)
    by_pkg = {c.package_id: c for c in cands}
    assert by_pkg[100].verdict == "keep"
    assert by_pkg[200].verdict == "delete"


def test_verdict_keep_on_name_match():
    scan = _scan((100, "Sky: Children of the Light"))
    cands = profile.build_candidates(scan, stayed=set(), keep_names={"Sky: Children of the Light"})
    assert cands[0].verdict == "keep"


def test_verdict_delete_without_playtime():
    scan = _scan((100, "Whatever Demo"))
    cands = profile.build_candidates(scan, stayed={1, 2, 3}, license_table={})
    assert cands[0].verdict == "delete"
    assert cands[0].license_state == ""


def test_app_ids_and_state_are_carried_over():
    scan = _scan((100, "Whatever Demo"))
    cands = profile.build_candidates(scan, stayed=set(), license_table={100: FakeInfo([1, 2], "Active")})
    assert cands[0].app_ids == [1, 2]
    assert cands[0].license_state == "Active"


def test_counts():
    scan = _scan((1, "A Demo"), (2, "B Demo"))
    cands = profile.build_candidates(scan, stayed=set(), keep_names={"A Demo"})
    assert profile.counts(cands) == {"keep": 1, "delete": 1}
