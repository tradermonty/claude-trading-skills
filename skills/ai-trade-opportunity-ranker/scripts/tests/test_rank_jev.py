"""Offline TypeSafe wire tests. No credentials or market feed are needed."""

import json
import socket
from copy import deepcopy
from unittest.mock import MagicMock

import pytest
import rank_jev
from rank_jev import MODEL, Jev, decode, make_job, mock_response


def _job():
    return make_job(
        "PRIVATE_TICKER",
        "snapshot-1373",
        {"path": [99, 100, 101], "rvol": 1.5, "spread_bps": None},
        {"vcp": "Check pivot quality.", "momentum": "Check continuation."},
        "rubric-v1",
    )


def _response(job):
    return mock_response(job, {"vcp": (84, 0.77, "now"), "momentum": (90, 0.49, "wait")})


def test_wire_uses_shared_market_state_and_opaque_ids():
    job = _job()
    wire = json.dumps(job["payload"])
    assert all(value not in wire for value in ("PRIVATE_TICKER", "snapshot-1373", "rubric-v1"))
    assert wire.count('"path"') == 1
    assert len(job["payload"]["questions"]) == 4
    assert job["payload"]["model"] == "jev-1.16.0"
    assert job["estimated_tokens"] > 0
    assert job["binding"] == _job()["binding"]
    assert job["payload"]["state"]["path"][-1] == 101
    assert decode(job, _response(job)) == {
        "vcp": {"status": "ok", "fit": 84, "confidence": 0.77, "timing": "now"},
        "momentum": {"status": "ok", "fit": 90, "confidence": 0.49, "timing": "wait"},
    }


def test_abstention_suppresses_score():
    job = _job()
    decoded = decode(job, mock_response(job, {"vcp": (100, 0.95, "abstain")}))
    assert decoded["vcp"] == {
        "status": "abstained",
        "fit": None,
        "confidence": None,
        "timing": "abstain",
    }
    assert decoded["momentum"]["status"] == "partial"


@pytest.mark.parametrize(
    ("criteria", "state"),
    [
        ({}, {}),
        ({"other": "test"}, {}),
        ({"vcp": {}}, {}),
        ({"vcp": "test"}, {"last": float("nan")}),
        ({"vcp": "test"}, {"path": [31, "private-note"]}),
    ],
)
def test_reject_bad_questions_or_data(criteria, state):
    with pytest.raises(ValueError):
        make_job("A", "s", state, criteria, "r")


@pytest.mark.parametrize("field", ["symbol", "snapshot_id", "rubric_id", "state", "criteria"])
def test_answers_from_another_request_are_rejected(field):
    base = {
        "symbol": "A",
        "snapshot_id": "s",
        "state": {"last": 88},
        "criteria": {"vcp": "x"},
        "rubric_id": "r",
    }
    other = {**base, field: {"state": {"last": 89}, "criteria": {"vcp": "y"}}.get(field, "changed")}
    job = make_job(**base)
    reply = mock_response(job, {"vcp": (99, 1, "now")})
    assert decode(make_job(**other), reply)["vcp"]["status"] == "malformed"


def test_reject_malformed_envelopes():
    job = _job()
    valid = _response(job)
    for reply in (
        None,
        [],
        {},
        {**valid, "model": "foreign"},
        {**valid, "answers": {}},
        {**valid, "answers": {**valid["answers"], "foreign": {}}},
        {**valid, "usage": None},
        {**valid, "usage": {"input_tokens": True, "output_tokens": 0}},
        {**valid, "usage": {"input_tokens": 5, "output_tokens": -1}},
    ):
        assert all(cell["status"] == "malformed" for cell in decode(job, reply).values())


@pytest.mark.parametrize(
    ("channel", "patch"),
    [
        (0, {"type": "choice"}),
        (0, {"legend": {}}),
        (0, {"score": 4.1}),
        (0, {"score": 1}),
        (0, {"score": True}),
        (0, {"confidence": None}),
        (0, {"confidence": float("nan")}),
        (0, {"probabilities": {}}),
        (1, {"choice": "abstain"}),
        (1, {"choice": "buy"}),
        (1, {"choice": []}),
        (1, {"confidence": 1.1}),
        (1, {"probabilities": {"now": 1, "wait": 1, "reject": 0, "abstain": 0}}),
    ],
)
def test_bad_answers_are_isolated(channel, patch):
    job = _job()
    response = _response(job)
    response["answers"][job["questions"]["vcp"][channel]].update(patch)
    decoded = decode(job, response)
    assert decoded["vcp"]["status"] == "malformed"
    assert decoded["momentum"]["status"] == "ok"


def test_local_binding_checked_on_replay():
    job = _job()
    reply = _response(job)
    for mutated in ({**job, "symbol": "MISMATCH"}, {**job, "questions": {}}, deepcopy(job)):
        if mutated == job:
            mutated["payload"]["state"]["path"].append(105)
        assert decode(mutated, reply)["vcp"]["status"] == "malformed"


def test_no_implicit_credentials_or_network(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    assert decode(_job(), _response(_job()))["vcp"]["status"] == "ok"
    with pytest.raises(ValueError, match="TYPESAFE_API_KEY"):
        Jev()


@pytest.fixture
def transport(monkeypatch):
    monkeypatch.setenv("TYPESAFE_API_KEY", "fictional")
    factory = MagicMock()
    monkeypatch.setattr(rank_jev, "HTTPSConnection", factory)
    response = factory.return_value.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.getheader.return_value = "4"
    return Jev(), factory, response


def test_https_request_and_headers(transport):
    send, factory, response = transport
    job = _job()
    expected = _response(job)
    response.read.return_value = json.dumps(expected).encode()
    out = send(job, 1.2)
    factory.assert_called_once_with("api.typesafe.ai", timeout=1.2)
    request = factory.return_value.request.call_args
    assert request.args == ("POST", "/v1/systemone")
    assert request.kwargs["headers"]["Authorization"] == "Bearer fictional"
    assert json.loads(request.kwargs["body"]) == job["payload"]
    assert out == {"status": "ok", "response": expected}
    assert expected["model"] == MODEL
    factory.return_value.close.assert_called_once()
    job["payload"]["other"] = "unexpected"
    assert send(job, 3)["status"] == "malformed"
    assert factory.call_count == 1


@pytest.mark.parametrize(
    ("http_status", "expected"),
    [
        (307, "failed"),
        (401, "failed"),
        (408, "timeout"),
        (429, "rate_limited"),
        (503, "unavailable"),
    ],
)
def test_no_redirects_or_http_error_logging(transport, http_status, expected):
    send, factory, response = transport
    response.status = http_status
    result = send(_job(), 1)
    assert result["status"] == expected and result["response"] is None
    if http_status in (429, 503):
        assert result["retry_after_s"] == 4
    response.read.assert_not_called()
    assert factory.call_count == 1


def test_bad_http_body_and_network_errors(transport):
    send, factory, response = transport
    for bad in (b"{}", b"invalid JSON", b'{"a": 1,"a": 2}', b"x" * (rank_jev._MAX_RESPONSE + 1)):
        response.read.return_value = bad
        assert send(_job(), 2) == {"status": "malformed", "response": None}
        assert response.read.call_args.args == (rank_jev._MAX_RESPONSE + 1,)
    for error, status in [(socket.timeout, "timeout"), (OSError, "unavailable")]:
        factory.return_value.request.side_effect = error("sensitive detail")
        assert send(_job(), 2) == {"status": status, "response": None}
