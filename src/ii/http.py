from __future__ import annotations

import logging
import random
import threading
import time
from urllib.parse import urlparse

import httpx

from .config import get_settings

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    def __init__(self, url: str, status: int, preview: str = "") -> None:
        super().__init__(f"HTTP {status} for {url}")
        self.url = url
        self.status = status
        self.preview = preview


class SecAccessError(HttpError):
    """SEC rejected the request. Almost always a missing or generic User-Agent."""


class RateLimiter:
    """Simple per-host minimum-interval limiter, safe for a single worker process."""

    def __init__(self, requests_per_second: float) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self.min_interval = 1.0 / requests_per_second
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        # Hold the lock across sleep: the pipeline is single-threaded, and this keeps
        # the spacing exact. Move to per-host locks if ingest is parallelised.
        with self._lock:
            now = time.monotonic()
            earliest = self._last.get(host, 0.0) + self.min_interval
            if earliest > now:
                time.sleep(earliest - now)
            self._last[host] = time.monotonic()


class HttpClient:
    def __init__(
        self,
        *,
        user_agent: str | None = None,
        requests_per_second: float | None = None,
        timeout: float = 60.0,
        max_retries: int = 5,
    ) -> None:
        settings = get_settings()
        self.user_agent = user_agent or settings.sec_user_agent
        self.limiter = RateLimiter(requests_per_second or settings.sec_rate_limit_rps)
        self.max_retries = max_retries
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self.user_agent,
                "Accept-Encoding": "gzip, deflate",
            },
        )

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def get(
        self,
        url: str,
        *,
        params: dict[str, object] | None = None,
        accept: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        host = urlparse(url).netloc
        merged = dict(headers or {})
        if accept:
            merged["Accept"] = accept

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.wait(host)
            try:
                response = self._client.get(url, params=params, headers=merged)
            except httpx.TransportError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise
                self._sleep_backoff(attempt, None)
                continue

            if response.status_code < 400:
                return response

            if response.status_code in RETRYABLE_STATUS and attempt < self.max_retries:
                retry_after = _retry_after_seconds(response)
                self._sleep_backoff(attempt, retry_after)
                last_error = HttpError(url, response.status_code)
                continue

            preview = response.text[:300].replace("\n", " ")
            if host.endswith("sec.gov") and response.status_code in (403, 429):
                raise SecAccessError(
                    url,
                    response.status_code,
                    "SEC rejected the request. Set SEC_USER_AGENT to a descriptive value "
                    "with a real contact email, e.g. 'IntelligentInvestor/0.1 (you@domain.com)'.",
                )
            raise HttpError(url, response.status_code, preview)

        raise HttpError(url, 0, f"exhausted retries: {last_error}")

    @staticmethod
    def _sleep_backoff(attempt: int, retry_after: float | None) -> None:
        if retry_after is not None:
            delay = min(retry_after, 60.0)
        else:
            delay = min(30.0, 2.0**attempt) + random.uniform(0.0, 1.0)
        log.warning("retrying in %.1fs (attempt %d)", delay, attempt + 1)
        time.sleep(delay)

    def get_json(self, url: str, **kwargs: object) -> object:
        response = self.get(url, accept="application/json", **kwargs)  # type: ignore[arg-type]
        return response.json()

    def get_text(self, url: str, **kwargs: object) -> str:
        response = self.get(url, **kwargs)  # type: ignore[arg-type]
        return response.text

    def post_json(
        self,
        url: str,
        payload: dict[str, object],
        *,
        headers: dict[str, str] | None = None,
    ) -> object:
        """POST JSON with the same retry policy as GET. Used by optional LLM providers."""
        host = urlparse(url).netloc
        merged = {"Accept": "application/json", **(headers or {})}
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.wait(host)
            try:
                response = self._client.post(url, json=payload, headers=merged)
            except httpx.TransportError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise
                self._sleep_backoff(attempt, None)
                continue

            if response.status_code < 400:
                return response.json()
            if response.status_code in RETRYABLE_STATUS and attempt < self.max_retries:
                self._sleep_backoff(attempt, _retry_after_seconds(response))
                last_error = HttpError(url, response.status_code)
                continue
            preview = response.text[:300].replace("\n", " ")
            raise HttpError(url, response.status_code, preview)
        raise HttpError(url, 0, f"exhausted retries: {last_error}")


def _retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
