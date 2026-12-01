import json

from slc import monitor, state


def test_store_roundtrip(tmp_path):
    s = state.Store(tmp_path / "s.json", default={"a": 1})
    assert s.get("a") == 1
    s.set("b", [1, 2])
    s.save()

    again = state.Store(tmp_path / "s.json")
    assert again.get("b") == [1, 2]


def test_store_bump(tmp_path):
    s = state.Store(tmp_path / "s.json")
    assert s.bump("ok") == 1
    assert s.bump("ok", 4) == 5


def test_store_survives_corrupt_file(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json", encoding="utf-8")
    s = state.Store(p, default={"x": 0})
    assert s.get("x") == 0


def test_event_log_append(tmp_path):
    log = state.EventLog(tmp_path / "e.jsonl")
    log.add(package_id=1, name="A", how="client")
    log.add(package_id=2, name="B", how="web")
    entries = log.entries()
    assert [e["package_id"] for e in entries] == [1, 2]
    assert all("ts" in e for e in entries)


def test_event_log_skips_bad_lines(tmp_path):
    p = tmp_path / "e.jsonl"
    p.write_text('{"package_id": 1}\nnot json\n{"package_id": 3}\n', encoding="utf-8")
    assert [e["package_id"] for e in state.EventLog(p).entries()] == [1, 3]


def test_monitor_render_contains_numbers():
    frame = {
        "removed": 5,
        "handled": 6,
        "rounds": 2,
        "candidates": 10,
        "to_delete": 9,
        "licenses_total": None,
        "active": 3,
        "inactive": 7,
        "rate": 0.5,
        "log": ["OK 1 A"],
    }
    text = monitor.render(frame)
    assert "removed" in text
    assert "active 3 / inactive 7" in text
    assert "OK 1 A" in text


def test_monitor_snapshot_without_scan(tmp_path, monkeypatch):
    monkeypatch.setattr("slc.paths.data_file", lambda name: tmp_path / name)
    frame = monitor.snapshot(port=1)
    assert frame["candidates"] == 0
    assert frame["removed"] == 0
