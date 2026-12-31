"""Durability and snapshot identity checks using a private, local test directory."""

import json

import monitor_store as store
import pytest
from monitor_engine import Monitor
from monitor_signals import main
from radar_replay import frames, replay


def test_restarting_every_step_never_replays_an_entry(tmp_path):
    history = tmp_path / "events.jsonl"
    for frame in frames():
        view, changes = store.step(tmp_path, "demo", **frame)
        original = history.read_bytes()
        assert view["journal_bytes"] == len(original)
        assert store.step(tmp_path, "demo", **frame) == (view, [])
        assert history.read_bytes() == original
    for frame in frames():
        assert store.step(tmp_path, "demo", **frame) == (view, [])
    assert [json.loads(line) for line in original.splitlines()] == replay()["events"]
    assert len(set(x["event_id"] for x in changes)) == len(changes)
    assert history.read_bytes() == original


@pytest.mark.parametrize("bytes_written", [0, 13, None])
def test_recover_crash_before_checkpoint_and_mid_append(tmp_path, monkeypatch, bytes_written):
    tape = iter(frames())
    store.step(tmp_path, "demo", **next(tape))
    store.step(tmp_path, "demo", **next(tape))
    frame = next(tape)

    def interrupted(folder, pending):
        with (folder / "events.jsonl").open("ab") as f:
            f.write(store._encode(pending["events"][0])[:bytes_written])
        raise OSError("test interruption")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_finish", interrupted)
        with pytest.raises(OSError):
            store.step(tmp_path, "demo", **frame)
    view, events = store.step(tmp_path, "demo", **frame)
    assert not events
    assert view["rankings"]["rebound"] == ["BOUNCE"]
    lines = (tmp_path / "events.jsonl").read_bytes().splitlines()
    assert [json.loads(line) for line in lines] == replay()["events"][:-1]
    assert not (tmp_path / ".pending.json").exists()


def test_interruption_after_current_published(tmp_path, monkeypatch):
    original = store._atomic
    frame = next(frames())

    def after_write(path, wire):
        original(path, wire)
        if path.name == "current.json":
            raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(store, "_atomic", after_write)
        with pytest.raises(OSError):
            store.step(tmp_path, "demo", **frame)
    before = (tmp_path / "events.jsonl").read_bytes()
    assert not store.step(tmp_path, "demo", **frame)[1]
    assert (tmp_path / "events.jsonl").read_bytes() == before


def test_configuration_or_corruption_cannot_reset_monitor(tmp_path):
    frame = next(frames())
    store.step(tmp_path, "id", **frame)
    with pytest.raises(ValueError):
        store.step(tmp_path, "different", **frame)
    with pytest.raises(ValueError):
        store.step(tmp_path, "id", confirmations=1, **frame)
    saved = tmp_path / "current.json"
    original = saved.read_bytes()
    saved.write_bytes(original.replace(b"APPROACHING", b"INVALIDATED"))
    with pytest.raises(ValueError):
        store.step(tmp_path, "id", **frame)
    saved.write_bytes(original)
    log = tmp_path / "events.jsonl"
    log.write_bytes(log.read_bytes()[:-1])
    with pytest.raises(ValueError):
        store.step(tmp_path, "id", **frame)
    saved.unlink()
    with pytest.raises(ValueError):
        store.step(tmp_path, "id", **frame)


def test_expiry_order_after_serialization(tmp_path):
    m = Monitor("demo")
    frame = next(frames(3))
    m.update(**frame)
    store.step(tmp_path, "demo", **frame)
    later = "2025-01-10T14:37:00Z"
    assert m.expire(later) == store.step(tmp_path, "demo", later)[1]


def test_cli_demo_and_file_cycle(tmp_path, capsys):
    assert main(["--demo"]) == 0
    assert json.loads(capsys.readouterr().out) == replay()
    frame = list(frames())[1]
    s, d = tmp_path / "s.json", tmp_path / "d.json"
    s.write_text(json.dumps(frame["snapshot"]))
    d.write_text(json.dumps(frame["decisions"]))
    opts = ["--store", str(tmp_path / "state"), "--watchlist-id", "demo", "--confirmations", "1"]
    assert main(opts + ["--snapshot", str(s), "--decisions", str(d), "--now", frame["now"]]) == 0
    assert json.loads(capsys.readouterr().out)["view"]["coverage"]["candidates"] == 1
    assert main(opts + ["--expire", "--now", "2025-01-10T14:35:20Z"]) == 0
    response = json.loads(capsys.readouterr().out)
    assert [e["kind"] for e in response["events"]] == ["expired"]
    assert not response["view"]["recent"][0]["active"]
    assert response["view"] == store._load(tmp_path / "state" / "current.json")


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--size", "100", "--demo"],
        ["--demo", "--store", "tmp"],
        ["--snapshot", "x"],
        ["--expire"],
        ["--demo", "--expire"],
    ],
)
def test_cli_rejects_inconsistent_modes(args):
    with pytest.raises(SystemExit) as err:
        main(args)
    assert err.value.code == 2


@pytest.mark.parametrize("text", ['{"x":1,"x":2}', "[1,2]", '{"x":'])
def test_bad_input_does_not_publish(tmp_path, capsys, text):
    p = tmp_path / "bad.json"
    p.write_text(text)
    assert (
        main(
            [
                "--snapshot",
                str(p),
                "--decisions",
                str(p),
                "--store",
                str(tmp_path / "state"),
                "--now",
                "2025-01-10T14:35:15Z",
                "--watchlist-id",
                "demo",
            ]
        )
        == 2
    )
    out = capsys.readouterr()
    assert not out.out and out.err and not (tmp_path / "state").exists()
