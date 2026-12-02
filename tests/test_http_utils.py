"""Tests for get_json retries, backoff, error handling and manifest registration."""

import json

import pytest
import requests

import src.http_utils as http_utils
import src.manifest as manifest


class FakeResponse:
    def __init__(self, status=200, body=b"[]", url="https://example.test/x"):
        self.status_code = status
        self.content = body
        self.url = url


def _setup(monkeypatch, tmp_path, responses):
    calls, sleeps = [], []
    queue = list(responses)

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params, timeout))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(http_utils.requests, "get", fake_get)
    monkeypatch.setattr(http_utils.time, "sleep", sleeps.append)
    monkeypatch.setattr(manifest, "MANIFEST_PATH", tmp_path / "MANIFEST.csv")
    return calls, sleeps


def test_success_after_retries_uses_exponential_backoff_and_registers(monkeypatch, tmp_path) -> None:
    body = json.dumps([{"a": 1}, {"a": 2}]).encode()
    calls, sleeps = _setup(monkeypatch, tmp_path, [
        requests.Timeout("slow"), FakeResponse(503), FakeResponse(200, b"not json"), FakeResponse(200, body),
    ])
    raw = tmp_path / "raw.json"
    data = http_utils.get_json("https://example.test/x", raw_path=raw, max_attempts=5, backoff_factor=2, timeout=7)
    assert data == [{"a": 1}, {"a": 2}]
    assert len(calls) == 4 and calls[0][2] == 7
    assert sleeps == [2, 4, 8]
    assert raw.read_bytes() == body
    assert "raw.json" in (tmp_path / "MANIFEST.csv").read_text(encoding="utf-8")


def test_stops_after_max_attempts_and_raises(monkeypatch, tmp_path) -> None:
    calls, sleeps = _setup(monkeypatch, tmp_path, [requests.ConnectionError("down")] * 3)
    raw = tmp_path / "raw.json"
    with pytest.raises(http_utils.HTTPFetchError, match="after 3 attempt"):
        http_utils.get_json("https://example.test/x", raw_path=raw, max_attempts=3, backoff_factor=1)
    assert len(calls) == 3
    assert not raw.exists()
    assert not (tmp_path / "MANIFEST.csv").exists()


def test_non_retryable_client_error_fails_immediately(monkeypatch, tmp_path) -> None:
    calls, _ = _setup(monkeypatch, tmp_path, [FakeResponse(404)])
    with pytest.raises(http_utils.HTTPFetchError, match="HTTP 404"):
        http_utils.get_json("https://example.test/x", max_attempts=5)
    assert len(calls) == 1


def test_defaults_come_from_config(monkeypatch, tmp_path) -> None:
    calls, _ = _setup(monkeypatch, tmp_path, [FakeResponse(200, b"{}")])
    http_utils.get_json("https://example.test/x")
    assert calls[0][2] == 30.0  # api.timeout in config.yaml
