"""TypeSafe Jev wire contract. Only an explicitly created Jev client reads a key."""

from __future__ import annotations

import hashlib
import json
import math
import os
import socket
from contextlib import closing
from copy import deepcopy
from http.client import HTTPException, HTTPSConnection

MODEL = "jev-1.16.0"
TEMPLATE_VERSION = "radar-jev-1"
_LEVELS = ("Contradicted", "Weak fit", "Mixed", "Good fit", "Strong fit")
_LEGEND = {str(i): level for i, level in enumerate(_LEVELS)}
_TIMING = {
    "now": "Ready for human review at this cutoff",
    "wait": "Developing but needs confirmation",
    "reject": "Invalidated or already passed",
    "abstain": "Insufficient evidence to judge",
}
_MAX_RESPONSE = 128 * 1024


def _wire(data):
    return json.dumps(
        data, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _questions(instructions):
    return (
        {
            "type": "score",
            "instructions": f"Rate setup fit from the observed fields. {instructions}",
            "criteria": list(_LEVELS),
        },
        {
            "type": "choice",
            "instructions": f"Assess timing for chart review. {instructions}",
            "criteria": dict(_TIMING),
        },
    )


def _identity(symbol, snapshot_id, rubric_id, state, pairs):
    identity = [symbol, snapshot_id, rubric_id, MODEL, TEMPLATE_VERSION, state, pairs]
    binding = hashlib.sha256(_wire(identity)).hexdigest()
    # The service echoes question names. Stable ordering avoids ambiguity on replay.
    ids = {
        s: (f"q{binding[:32]}_{i}s", f"q{binding[:32]}_{i}t") for i, s in enumerate(sorted(pairs))
    }
    return "sha256:" + binding, ids


def make_job(symbol, snapshot_id, state, criteria, rubric_id):
    """Bind the shared, pre-filtered numeric state and questions to local metadata."""
    if not criteria or not set(criteria) <= {"vcp", "rebound", "momentum", "pullback"}:
        raise ValueError("Unknown or empty strategy set")
    if not all(isinstance(t, str) and t.strip() for t in criteria.values()):
        raise ValueError("Expected one instruction per strategy")
    for value in state.values():
        values = value if isinstance(value, list) else [value]
        if any(v is not None and type(v) not in (int, float) for v in values):
            raise ValueError("Only numeric market data or null may be sent")
    pairs = {key: _questions(text) for key, text in criteria.items()}
    binding, ids = _identity(symbol, snapshot_id, rubric_id, state, pairs)
    questions = {key: q for s in pairs for key, q in zip(ids[s], pairs[s])}
    payload = {"model": MODEL, "state": deepcopy(state), "questions": questions}
    return {
        "symbol": symbol,
        "snapshot_id": snapshot_id,
        "rubric_id": rubric_id,
        "binding": binding,
        "strategies": list(criteria),
        "questions": ids,
        "payload": payload,
        "estimated_tokens": math.ceil(len(_wire(payload)) / 4),
    }


def _intact(job):
    """Detect local mutations before dispatch or replay against a different snapshot."""
    try:
        payload = job["payload"]
        questions = payload["questions"]
        pairs = {s: tuple(questions[k] for k in job["questions"][s]) for s in job["strategies"]}
        binding, ids = _identity(
            job["symbol"], job["snapshot_id"], job["rubric_id"], payload["state"], pairs
        )
        return (
            payload.keys() == {"model", "state", "questions"}
            and payload["model"] == MODEL
            and len(questions) == 2 * len(ids)
            and job["binding"] == binding
            and job["questions"] == ids
        )
    except (KeyError, TypeError, ValueError):
        return False


def _valid_envelope(job, response):
    if not isinstance(response, dict) or response.get("model") != MODEL:
        return False
    answers, usage = response.get("answers"), response.get("usage")
    if not isinstance(answers, dict) or not answers or not isinstance(usage, dict):
        return False
    if not set(answers) <= job["payload"]["questions"].keys():
        return False
    return all(
        type(usage.get(key)) is int and 0 <= usage[key] <= 2**53 - 1
        for key in ("input_tokens", "output_tokens")
    )


def _within(value, upper=1):
    # Also rejects booleans, NaN and infinities.
    return type(value) in (float, int) and 0 <= value <= upper


def _distribution(answer, kind, choices):
    if not isinstance(answer, dict) or answer.get("type") != kind:
        raise ValueError("Wrong answer type")
    probs = answer.get("probabilities")
    if (
        not _within(answer.get("confidence"))
        or not isinstance(probs, dict)
        or probs.keys() != choices.keys()
        or not all(_within(v) for v in probs.values())
        or abs(sum(probs.values()) - 1) > 0.001
    ):
        raise ValueError("Invalid probabilities or confidence")
    return probs


def _blank(status):
    return {"status": status, "fit": None, "confidence": None, "timing": None}


def _pair(score, timing):
    score_probs = _distribution(score, "score", _LEGEND)
    choice_probs = _distribution(timing, "choice", _TIMING)
    value, choice = score.get("score"), timing.get("choice")
    expected = sum(int(k) * p for k, p in score_probs.items())
    if (
        score.get("legend") != _LEGEND
        or not _within(value, 4)
        or abs(value - expected) > 0.005
        or not isinstance(choice, str)
        or choice_probs.get(choice) != max(choice_probs.values())
    ):
        raise ValueError("Inconsistent answer")
    if choice == "abstain":
        return {**_blank("abstained"), "timing": choice}
    return {
        "status": "ok",
        "fit": round(value * 25, 6),
        "confidence": score["confidence"],
        "timing": choice,
    }


def decode(job, response):
    """Reject foreign response IDs globally. Isolate missing or damaged pairs."""
    if not _intact(job) or not _valid_envelope(job, response):
        return {s: _blank("malformed") for s in job["strategies"]}
    answers, result = response["answers"], {}
    for strategy, (score_id, timing_id) in job["questions"].items():
        if score_id not in answers or timing_id not in answers:
            result[strategy] = _blank("partial")
            continue
        try:
            result[strategy] = _pair(answers[score_id], answers[timing_id])
        except ValueError:
            result[strategy] = _blank("malformed")
    return result


def mock_response(job, answers):
    """Produce a synthetic response for the offline fixtures. No prediction is made."""
    output = {}
    for strategy, (fit, confidence, choice) in answers.items():
        score_id, timing_id = job["questions"][strategy]
        value = fit / 25
        # Interpolate neighboring levels so that probabilities recover the fixture score.
        output[score_id] = {
            "type": "score",
            "score": value,
            "confidence": confidence,
            "legend": dict(_LEGEND),
            "probabilities": {i: max(0, 1 - abs(int(i) - value)) for i in _LEGEND},
        }
        output[timing_id] = {
            "type": "choice",
            "choice": choice,
            "confidence": confidence,
            "probabilities": {key: int(key == choice) for key in _TIMING},
        }
    return {
        "model": MODEL,
        "answers": output,
        "usage": {"input_tokens": job["estimated_tokens"], "output_tokens": 0},
    }


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate provider field")
    return result


def _read(job, response):
    if response.status != 200:
        if response.status == 429 or 500 <= response.status < 600:
            status = "rate_limited" if response.status == 429 else "unavailable"
            result = {"status": status, "response": None}
            delay = response.getheader("Retry-After", "")
            if delay.isascii() and delay.isdigit() and len(delay) <= 9:
                result["retry_after_s"] = int(delay)
            return result
        return {"status": "timeout" if response.status == 408 else "failed", "response": None}
    raw = response.read(_MAX_RESPONSE + 1)
    if len(raw) <= _MAX_RESPONSE:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if _valid_envelope(job, data):
            return {"status": "ok", "response": data}
    return {"status": "malformed", "response": None}


class Jev:
    """Opt-in, single-attempt HTTPS transport with no redirects or response logging."""

    def __init__(self):
        key = os.getenv("TYPESAFE_API_KEY")
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("A valid TYPESAFE_API_KEY is required for Jev")
        self._authorization = f"Bearer {key}"

    def __call__(self, job, timeout_s):
        if not _intact(job):
            return {"status": "malformed", "response": None}
        headers = {"Content-Type": "application/json", "Authorization": self._authorization}
        try:
            with closing(HTTPSConnection("api.typesafe.ai", timeout=timeout_s)) as client:
                client.request("POST", "/v1/systemone", body=_wire(job["payload"]), headers=headers)
                with client.getresponse() as response:
                    return _read(job, response)
        except (socket.timeout, TimeoutError):
            status = "timeout"
        except (HTTPException, OSError):
            status = "unavailable"
        except (ValueError, RecursionError):
            status = "malformed"
        return {"status": status, "response": None}
