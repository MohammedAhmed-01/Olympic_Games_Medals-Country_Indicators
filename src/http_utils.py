"""HTTP utilities: JSON GET with retries, exponential backoff, logging and raw-file registration (R2, T2.1)."""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from . import manifest
from .config import PROJECT_ROOT, get
from .logging_setup import get_logger


LOGGER = get_logger("http_utils")

# HTTP statuses worth retrying; every other 4xx is a permanent client error.
RETRYABLE_STATUS = {408, 425, 429}


class HTTPFetchError(RuntimeError):
    """Raised when a JSON request still fails after the configured number of attempts."""


def utc_now() -> str:
    """Return an ISO 8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _is_retryable_status(status: int) -> bool:
    return status >= 500 or status in RETRYABLE_STATUS


def get_json(url: str, params: dict[str, Any] | None = None, raw_path: str | Path | None = None,
             notes: str = "Raw API response", timeout: float | None = None,
             max_attempts: int | None = None, backoff_factor: float | None = None) -> Any:
    """GET ``url`` and return parsed JSON.

    Defaults come from ``config.yaml`` (``api.timeout``, ``api.retries`` = maximum number of
    attempts, ``api.backoff_factor``). Before attempt ``n`` (n >= 2) the function sleeps
    ``backoff_factor * 2 ** (n - 2)`` seconds. Timeouts, connection errors, HTTP 5xx/408/425/429
    and invalid JSON are retried; other HTTP 4xx errors fail immediately. After the last failed
    attempt an :class:`HTTPFetchError` is raised, so callers never continue with incomplete data.
    On success the exact response bytes are written to ``raw_path`` (if given) and registered via
    :func:`src.manifest.register_file`.
    """
    timeout = float(get("api", "timeout")) if timeout is None else float(timeout)
    attempts = int(get("api", "retries")) if max_attempts is None else int(max_attempts)
    backoff = float(get("api", "backoff_factor")) if backoff_factor is None else float(backoff_factor)
    if attempts < 1:
        raise ValueError("api.retries (maximum attempts) must be at least 1")

    last_error = "no attempt made"
    for attempt in range(1, attempts + 1):
        if attempt > 1:
            delay = backoff * (2 ** (attempt - 2))
            LOGGER.info("Backing off %.2fs before attempt %d/%d for %s", delay, attempt, attempts, url)
            time.sleep(delay)
        LOGGER.info("GET %s params=%s attempt %d/%d (timeout=%ss)", url, params, attempt, attempts, timeout)
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except requests.Timeout as error:
            last_error = f"timeout after {timeout}s: {error}"
            LOGGER.warning("Attempt %d/%d failed for %s: %s", attempt, attempts, url, last_error)
            continue
        except requests.ConnectionError as error:
            last_error = f"connection error: {error}"
            LOGGER.warning("Attempt %d/%d failed for %s: %s", attempt, attempts, url, last_error)
            continue
        except requests.RequestException as error:
            last_error = f"request error: {error}"
            LOGGER.warning("Attempt %d/%d failed for %s: %s", attempt, attempts, url, last_error)
            continue

        status = response.status_code
        if status >= 400:
            last_error = f"HTTP {status}"
            LOGGER.warning("Attempt %d/%d failed for %s: %s", attempt, attempts, url, last_error)
            if not _is_retryable_status(status):
                raise HTTPFetchError(f"GET {url} failed with non-retryable {last_error}")
            continue

        try:
            payload = json.loads(response.content.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            last_error = f"invalid JSON: {error}"
            LOGGER.warning("Attempt %d/%d failed for %s: %s", attempt, attempts, url, last_error)
            continue

        LOGGER.info("GET %s succeeded on attempt %d/%d (HTTP %d, %d bytes)",
                    url, attempt, attempts, status, len(response.content))
        if raw_path is not None:
            _save_raw(Path(raw_path), response.content, response.url or url, payload, notes)
        return payload

    raise HTTPFetchError(f"GET {url} failed after {attempts} attempt(s); last error: {last_error}")


def _save_raw(path: Path, content: bytes, source_url: str, payload: Any, notes: str) -> None:
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    rows = len(payload) if isinstance(payload, (list, dict)) else 1
    manifest.register_file(path, source_url, utc_now(), rows, notes)
    LOGGER.info("Saved and registered raw response: %s (%d records)", path, rows)
