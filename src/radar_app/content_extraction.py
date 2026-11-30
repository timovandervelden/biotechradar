"""Letterlijke kopie van V3 `src/content_extraction.py` (biotech-radarv3, commit fb786e1).

De inname haalt hiermee artikeltekst op met dezelfde uitkomst als V3.
"""

# Oorspronkelijke V3-toelichting:
# Provider-based article extraction for thin RSS items.
#
# This module is deliberately independent from the dashboard.  It can be copied
# to the running V3 checkout as ``src/content_extraction.py`` and called from
# the existing enrichment stage.  RSS text remains the original lead; extracted
# text is a separate, provenance-bearing result.

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen


DEFAULT_MIN_RSS_CHARS = 800
DEFAULT_MIN_EXTRACTED_CHARS = 280
DEFAULT_MAX_RESPONSE_BYTES = 4_000_000
DEFAULT_TIMEOUT_SECONDS = 20
DEFAULT_USER_AGENT = "RVO-AI-Radar/3.1 (+public-source-content-extraction)"


@dataclass(frozen=True)
class ExtractionResult:
    requested_url: str
    final_url: str | None
    text: str
    status: str
    method: str
    provider: str | None
    fetched_at: str
    content_hash: str | None
    http_status: int | None = None
    error: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_text(text: str) -> str | None:
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_text(value: str | None) -> str:
    text = html.unescape(value or "")
    text = re.sub(
        r"<(script|style|nav|footer|header|aside|form|svg|noscript)\b[^>]*>.*?</\1>",
        " ",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<figure\b[^>]*>.*?</figure>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<img\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        if re.search(
            r"appeared first on|read more at|continue reading at|source:\s|originally published at",
            line,
            flags=re.IGNORECASE,
        ):
            continue
        lines.append(line)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _local_html_extract(html_text: str) -> str:
    for tag in ("article", "main"):
        match = re.search(
            rf"<{tag}\b[^>]*>(.*?)</{tag}>",
            html_text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if match:
            return _clean_text(match.group(1))
    body = re.search(r"<body\b[^>]*>(.*?)</body>", html_text, flags=re.IGNORECASE | re.DOTALL)
    return _clean_text(body.group(1) if body else html_text)


def _rss_looks_truncated(raw_text: str | None) -> bool:
    """Detect common feed markers that mean a long RSS field is still a lead."""
    raw = str(raw_text or "").lower()
    return bool(
        re.search(
            r"read[- ]more|continue reading|read-more-container|#more[-=]|\.{3,}|…",
            raw,
            flags=re.IGNORECASE,
        )
    )


def _payload_text(payload: Any) -> tuple[str, str | None]:
    """Read both Jina's JSON response and its plain Markdown response."""
    if isinstance(payload, dict):
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        for key in ("content", "markdown", "text"):
            value = data.get(key) if isinstance(data, dict) else None
            if isinstance(value, str):
                final_url = data.get("url") or data.get("sourceURL")
                return value, final_url if isinstance(final_url, str) else None
    if isinstance(payload, str):
        return payload, None
    return "", None


class ContentExtractor:
    """Extract only when RSS text is thin, then fall back to direct HTML."""

    def __init__(
        self,
        *,
        provider: str = "jina",
        api_key: str | None = None,
        min_rss_chars: int = DEFAULT_MIN_RSS_CHARS,
        min_extracted_chars: int = DEFAULT_MIN_EXTRACTED_CHARS,
        timeout: int = DEFAULT_TIMEOUT_SECONDS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        opener: Callable[..., Any] = urlopen,
        resolve_host: Callable[..., Any] = socket.getaddrinfo,
    ) -> None:
        self.provider = provider
        self.api_key = api_key
        self.min_rss_chars = min_rss_chars
        self.min_extracted_chars = min_extracted_chars
        self.timeout = timeout
        self.max_response_bytes = max_response_bytes
        self.opener = opener
        self.resolve_host = resolve_host

    def extract(self, url: str, rss_text: str | None = None) -> ExtractionResult:
        now = _now()
        rss_clean = _clean_text(rss_text)
        if len(rss_clean) >= self.min_rss_chars and not _rss_looks_truncated(rss_text):
            return ExtractionResult(
                requested_url=url,
                final_url=url,
                text=rss_clean,
                status="rss_sufficient",
                method="rss",
                provider=None,
                fetched_at=now,
                content_hash=_hash_text(rss_clean),
            )
        if self.provider in {"none", "disabled", "off"}:
            return self._failure(url, "disabled", "external extraction disabled", now)
        if not _safe_public_url_with(self.resolve_host, url):
            return self._failure(url, "blocked_url", "unsafe or non-public URL", now)

        if self.provider == "jina":
            result = self._jina(url, now)
            if result.status == "extracted":
                return result
            fallback = self._direct_html(url, now)
            if fallback.status == "extracted":
                return fallback
            return self._failure(
                url,
                result.status if result.status != "provider_error" else fallback.status,
                result.error or fallback.error,
                now,
            )
        return self._direct_html(url, now)

    def _jina(self, url: str, now: str) -> ExtractionResult:
        reader_url = "https://r.jina.ai/" + quote(url, safe=":/?&=#%")
        headers = {
            "Accept": "application/json",
            "DNT": "1",
            "User-Agent": DEFAULT_USER_AGENT,
            # Menu's en voetteksten weglaten: op sites als europa.eu noemen zij "novel food", "funding" en "Nederlands"
            # en zetten zo ieder artikel binnen de scope.
            "X-Remove-Selector": "header, nav, footer",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            response = self.opener(Request(reader_url, headers=headers), timeout=self.timeout)
            raw = _read_limited(response, self.max_response_bytes)
            http_status = getattr(response, "status", None)
        except HTTPError as exc:
            return self._failure(url, "provider_error", f"http_{exc.code}", now, exc.code)
        except ValueError as exc:
            return self._failure(url, "too_large", str(exc), now)
        except (OSError, URLError, TimeoutError) as exc:
            return self._failure(url, "provider_error", type(exc).__name__, now)
        try:
            decoded = raw.decode("utf-8", errors="replace")
            try:
                payload: Any = json.loads(decoded)
            except json.JSONDecodeError:
                payload = decoded
            text, final_url = _payload_text(payload)
        except (UnicodeError, ValueError) as exc:
            return self._failure(url, "provider_error", type(exc).__name__, now, http_status)
        cleaned = _clean_text(text)
        if len(cleaned) < self.min_extracted_chars:
            return self._failure(url, "too_thin", "provider returned insufficient text", now, http_status)
        return ExtractionResult(
            requested_url=url,
            final_url=final_url or url,
            text=cleaned,
            status="extracted",
            method="content_api",
            provider="jina_reader",
            fetched_at=now,
            content_hash=_hash_text(cleaned),
            http_status=http_status,
        )

    def _direct_html(self, url: str, now: str) -> ExtractionResult:
        try:
            response = self.opener(
                Request(url, headers={"Accept": "text/html,application/xhtml+xml", "User-Agent": DEFAULT_USER_AGENT}),
                timeout=self.timeout,
            )
            content_type = str(getattr(response, "headers", {}).get("content-type", "")).lower()
            if content_type and "html" not in content_type:
                return self._failure(url, "not_html", content_type, now, getattr(response, "status", None))
            raw = _read_limited(response, self.max_response_bytes)
            encoding = getattr(response, "encoding", None) or "utf-8"
            text = _local_html_extract(raw.decode(encoding, errors="replace"))
            http_status = getattr(response, "status", None)
        except HTTPError as exc:
            return self._failure(url, "fetch_failed", f"http_{exc.code}", now, exc.code)
        except ValueError as exc:
            return self._failure(url, "too_large", str(exc), now)
        except (OSError, URLError, TimeoutError, LookupError) as exc:
            return self._failure(url, "fetch_failed", type(exc).__name__, now)
        if len(text) < self.min_extracted_chars:
            return self._failure(url, "too_thin", "direct HTML returned insufficient text", now, http_status)
        return ExtractionResult(
            requested_url=url,
            final_url=getattr(response, "url", None) or url,
            text=text,
            status="extracted",
            method="direct_html_fallback",
            provider=None,
            fetched_at=now,
            content_hash=_hash_text(text),
            http_status=http_status,
        )

    @staticmethod
    def _failure(
        url: str,
        status: str,
        error: str | None,
        now: str,
        http_status: int | None = None,
    ) -> ExtractionResult:
        return ExtractionResult(
            requested_url=url,
            final_url=None,
            text="",
            status=status,
            method="none",
            provider=None,
            fetched_at=now,
            content_hash=None,
            http_status=http_status,
            error=error,
        )


def _safe_public_url_with(resolve_host: Callable[..., Any], url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    try:
        addresses = {info[4][0] for info in resolve_host(parsed.hostname, parsed.port or 443)}
    except OSError:
        return False
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


def safe_public_url(url: str) -> bool:
    """Public wrapper used by the legacy enrichment tests and callers."""
    return _safe_public_url_with(socket.getaddrinfo, url)


def _read_limited(response: Any, max_bytes: int) -> bytes:
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("response_too_large")
    return data
