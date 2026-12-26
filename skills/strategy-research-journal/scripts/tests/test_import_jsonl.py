"""Journal import format detection and atomic parsing."""

import json

import journal
import journal_fixtures as jf
import pytest


@pytest.mark.parametrize("first, later", [("  ", "  "), ("", "\t"), ("\t", " \t")])
def test_import_indented_jsonl(tmp_path, capsys, first, later):
    target = tmp_path / "journal"
    jf.make_journal(target, events=[])
    events = jf.declarations()
    src = tmp_path / "events.jsonl"
    src.write_text(first + ("\n" + later).join(map(json.dumps, events)) + "\n")
    assert journal.main(["import", "--journal", str(target), "--file", str(src)]) == 0
    assert len(json.loads(capsys.readouterr().out)["appended"]) == len(events)


@pytest.mark.parametrize("bad", ['{"type":', '{"type":"note","type":"note"}', '{"x":NaN}'])
def test_invalid_indented_record_leaves_log_unchanged(tmp_path, capsys, bad):
    target = tmp_path / "journal"
    jf.make_journal(target, events=[])
    log = target / "events.jsonl"
    before = log.read_bytes()
    src = tmp_path / "events.jsonl"
    src.write_text(json.dumps(jf.declarations()[0]) + "\n\t" + bad)
    assert journal.main(["import", "--journal", str(target), "--file", str(src)]) == 2
    assert "input_invalid" in capsys.readouterr().err
    assert log.read_bytes() == before


def test_pretty_documents_with_nested_objects(tmp_path):
    event = {"payload": {"items": [{"value": 1}]}}
    src = tmp_path / "events.json"
    for document in (event, [event]):
        src.write_text(json.dumps(document, indent=2))
        assert journal._load_events(str(src)) == [event]
