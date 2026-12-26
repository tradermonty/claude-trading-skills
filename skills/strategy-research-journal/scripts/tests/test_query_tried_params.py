"""Query mode selection when a tried-params file is supplied."""

import json

import journal
import journal_fixtures as jf
import pytest


@pytest.mark.parametrize("scope", [[], ["--family", "trend-tilt"]])
def test_query_rejects_null_tried_params(tmp_path, capsys, scope):
    path = tmp_path / "journal"
    jf.make_journal(path)
    params = tmp_path / "params.json"
    params.write_text("null")

    assert (
        journal.main(["query", "--journal", str(path), "--tried-params", str(params), *scope]) == 2
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "input_invalid: --tried-params needs a JSON object" in captured.err


def test_family_query_with_empty_params_object_searches_trials(tmp_path, capsys):
    path = tmp_path / "journal"
    jf.make_journal(path)
    params = tmp_path / "params.json"
    params.write_text("{}")
    args = ["query", "--journal", str(path), "--family", "trend-tilt"]

    assert journal.main([*args, "--tried-params", str(params)]) == 0
    assert json.loads(capsys.readouterr().out)["query"] == "tried_params"
    assert journal.main(args) == 0
    assert json.loads(capsys.readouterr().out)["query"] == "family"
