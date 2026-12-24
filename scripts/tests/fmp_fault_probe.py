#!/usr/bin/env python3
"""Run one skill CLI under a simulated FMP HTTP fault (issue #507).

This helper is only imported/executed by tests; it is not part of any skill package.
"""

from __future__ import annotations

import json
import os
import runpy
import socket
import sys
import time
import types
from pathlib import Path

import requests


def _response(status_code: int, url: str, text_body: str, json_body):
    class FakeResponse:
        def __init__(self):
            self.status_code = status_code
            self.ok = 200 <= status_code < 300
            self.reason = "OK" if self.ok else "FAKE ERROR"
            self.url = url
            self.headers = {}
            self.encoding = "utf-8"
            self.text = text_body
            self.content = text_body.encode("utf-8")
            self._json_body = json_body

        def json(self):
            return self._json_body

        def raise_for_status(self):
            if not self.ok:
                raise requests.HTTPError(f"{self.status_code} {self.reason}", response=self)

        def iter_content(self, chunk_size=8192):
            del chunk_size
            yield self.content

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.close()
            return False

    return FakeResponse()


class _BlockedModule(types.ModuleType):
    def __getattr__(self, name):
        def blocked(*_args, **_kwargs):
            raise RuntimeError("network module disabled in offline fault probe")

        return blocked


def _install_network_guards(attempts: list[dict]) -> None:
    def blocked(event, *_args, **_kwargs):
        attempts.append({"event": event})
        raise RuntimeError(f"network disabled in offline fault probe: {event}")

    def audit(event, _info):
        if event in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.gethostbyaddr",
            "socket.sendto",
        }:
            blocked(event)

    sys.addaudithook(audit)
    for name in ("connect", "connect_ex", "sendto", "sendmsg"):
        if hasattr(socket.socket, name):
            setattr(socket.socket, name, lambda *_a, _n=name, **_k: blocked(_n))
    for name in (
        "create_connection",
        "getaddrinfo",
        "gethostbyname",
        "gethostbyname_ex",
        "gethostbyaddr",
        "getnameinfo",
    ):
        if hasattr(socket, name):
            setattr(socket, name, lambda *_a, _n=name, **_k: blocked(_n))
    yfinance = _BlockedModule("yfinance")
    yfinance.download = lambda *_a, **_k: (_ for _ in ()).throw(
        RuntimeError("yfinance disabled in offline fault probe")
    )
    yfinance.Ticker = lambda *_a, **_k: (_ for _ in ()).throw(
        RuntimeError("yfinance disabled in offline fault probe")
    )
    sys.modules["yfinance"] = yfinance
    for name in ("curl_cffi", "curl_cffi.requests"):
        sys.modules[name] = _BlockedModule(name)


def _main(argv: list[str]) -> int:
    target, mode, args_file, log_file = argv[1:5]
    args = json.loads(Path(args_file).read_text(encoding="utf-8"))
    api_key = os.environ.get("FMP_API_KEY", "")
    request_log: list[dict] = []
    network_attempts: list[dict] = []

    def fake_request(self, method, url, *args, **kwargs):
        del self, args, kwargs
        request_log.append({"method": str(method).upper(), "url": str(url)})
        if mode == "timeout":
            raise requests.exceptions.ReadTimeout(
                f"simulated timeout https://example.test/?apikey={api_key}"
            )
        if mode == "429":
            return _response(
                429,
                str(url),
                f"simulated rate limit apikey={api_key}",
                [],
            )
        if mode == "empty":
            return _response(200, str(url), "[]", [])
        raise ValueError(f"unknown probe mode: {mode}")

    requests.sessions.Session.request = fake_request
    time.sleep = lambda _seconds: None
    _install_network_guards(network_attempts)

    sys.argv = [target, *args]
    sys.path.insert(0, str(Path(target).resolve().parent))
    code = 0
    unhandled = None
    try:
        runpy.run_path(target, run_name="__main__")
    except SystemExit as exc:
        if isinstance(exc.code, int):
            code = exc.code
        elif exc.code is None:
            code = 0
        else:
            print(exc.code, file=sys.stderr)
            code = 1
    except BaseException as exc:
        unhandled = f"{type(exc).__name__}: {exc}"
        print(f"UNHANDLED {unhandled}", file=sys.stderr)
        code = 99
    Path(log_file).write_text(
        json.dumps(
            {
                "code": code,
                "requests": request_log,
                "network_attempts": network_attempts,
                "unhandled": unhandled,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return code


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
