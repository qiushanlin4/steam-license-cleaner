from slc import licenses


SAMPLE = """
License packageID 0:
 - State   : ActiveActive (flags 0x200) - Purchased : Tue Nov 19 15:27:41 2019 in "", ComplimentaryComplimentary
 - Apps\t: 5, 7, 8, 90, 205, (4 in total)
 - Depots   : 1, 2, 3, 4,

License packageID 433834:
 - State   : InactiveInactive (flags 0x208) - Purchased : Sat Feb 15 16:06:38 2020 in "CN", ComplimentaryComplimentary
 - Apps\t: 221100, 1024020,  (2 in total)
 - Depots   : 221101, 1024021,  (2 in total)
"""


def test_parse_states_and_apps():
    table = licenses.parse(SAMPLE)
    assert set(table) == {0, 433834}
    assert table[0].is_active
    assert table[0].apps == [5, 7, 8, 90, 205]
    assert not table[433834].is_active
    assert table[433834].apps == [221100, 1024020]


def test_state_is_undoubled():
    table = licenses.parse(SAMPLE)
    assert "ActiveActive" not in table[0].state
    assert table[0].state == "Active"


def test_summary_counts():
    table = licenses.parse(SAMPLE)
    assert licenses.summarize(table) == {"Active": 1, "Inactive": 1}


def test_empty_input():
    assert licenses.parse("") == {}
