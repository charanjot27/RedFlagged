"""The guard: looks at every outgoing request just before it leaves, and warns or blocks.

Hooks (installed once, removed by ``stop()``):
* ``http.client.HTTPConnection.request``: urllib, http.client and anything built on them.
* ``urllib3.connection.HTTPConnection.request``: requests and urllib3 (if installed).
* ``httpx.Client.send`` / ``httpx.AsyncClient.send`` (if installed).
* ``aiohttp.ClientSession._request`` (if installed).
* ``socket.create_connection``: destination only (raw sockets have no request to read).

Everything is checked before a single byte is sent, so ``block`` mode stops the request cleanly.
"""

from __future__ import annotations

import contextlib
import functools
import logging
import socket
import sys
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from . import _context
from .api import Client, default_server
from .detectors import Finding, at_least, host_matches, is_local, scan_request

log = logging.getLogger("redflagged_shield")
log.addHandler(logging.NullHandler())  # we print our own line; without this Python would print it twice

MODES = ("warn", "block", "log")


class DataLeakBlocked(RuntimeError):
    """Raised in block mode instead of sending a request that would leak sensitive data.

    Not an OSError on purpose: HTTP libraries wrap network errors, which would hide the reason.
    """

    def __init__(self, event: "LeakEvent") -> None:
        super().__init__(event.message)
        self.event = event


@dataclass(frozen=True)
class LeakEvent:
    host: str
    method: str
    url: str  # without the query string
    findings: Tuple[Finding, ...]
    mode: str
    blocked: bool
    library: str = ""

    @property
    def message(self) -> str:
        what = ", ".join(f"{f.label} ({f.preview}) in {f.where}" for f in self.findings[:4])
        more = f" and {len(self.findings) - 4} more" if len(self.findings) > 4 else ""
        action = "BLOCKED" if self.blocked else "sent (warn mode)"
        return f"🚩 Red Flagged Shield: {what}{more} → {self.host} [{action}]"

    def to_dict(self) -> dict:
        return {
            "host": self.host,
            "method": self.method,
            "url": self.url,
            "mode": self.mode,
            "blocked": self.blocked,
            "library": self.library,
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass
class Settings:
    mode: str = "warn"
    allow_hosts: Tuple[str, ...] = ()
    on_event: Optional[Callable[[LeakEvent], Any]] = None
    check_destinations: bool = False
    server: Optional[str] = None
    api_key: Optional[str] = None
    min_severity: str = "medium"
    stream: Any = None
    events: List[LeakEvent] = field(default_factory=list)


class DestinationChecker:
    """Asks Red Flagged about each new destination once, in the background. Never sends payloads."""

    def __init__(self, guard: "Guard") -> None:
        self.guard = guard
        self.client = Client(guard.settings.server, guard.settings.api_key)
        self.server_host = (urlsplit(self.client.server).hostname or "").lower()
        self._lock = threading.Lock()
        self._seen: Dict[str, str] = {}  # host -> "pending" | verdict | "error"
        self._threads: List[threading.Thread] = []

    def verdict(self, host: str) -> Optional[str]:
        with self._lock:
            return self._seen.get(host)

    def note(self, host: str, scheme: str = "https") -> None:
        if not host or host == self.server_host or is_local(host):
            return
        with self._lock:
            if host in self._seen:
                return
            self._seen[host] = "pending"
        thread = threading.Thread(
            target=self._check, args=(host, scheme), name=f"rf-shield-{host}", daemon=True
        )
        self._threads.append(thread)
        thread.start()

    def wait(self, timeout: float = 30) -> None:
        for thread in list(self._threads):
            thread.join(timeout)

    def _check(self, host: str, scheme: str) -> None:
        with _context.internal():
            try:
                verdict = self.client.destination_verdict(f"{scheme}://{host}/")
            except Exception as exc:  # fail open: never break the app because a check failed
                verdict = "error"
                self.guard.notice(f"🚩 Red Flagged Shield: could not check {host} ({exc}); continuing.")
        with self._lock:
            self._seen[host] = verdict
        if verdict == "DANGER":
            finding = Finding("dangerous_destination", "high", "destination", host, host)
            self.guard.report(
                LeakEvent(host, "", f"{scheme}://{host}/", (finding,), self.guard.settings.mode, False)
            )


class Guard:
    def __init__(self, settings: Settings) -> None:
        if settings.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.settings = settings
        self.destinations = DestinationChecker(self) if settings.check_destinations else None
        self._lock = threading.Lock()

    # -- the decision ------------------------------------------------------------------------

    def allowed_host(self, host: str) -> bool:
        return not host or is_local(host) or host_matches(host, self.settings.allow_hosts)

    def inspect(
        self,
        *,
        library: str,
        method: str,
        url: str,
        host: str,
        headers: Optional[Iterable[Tuple[str, str]]] = None,
        body: object = None,
    ) -> None:
        """Raises DataLeakBlocked in block mode; otherwise only reports."""
        if _context.is_internal():
            return
        host = (host or "").lower().strip("[]")
        if self.allowed_host(host):
            return
        findings = at_least(scan_request(host, url, headers, body), self.settings.min_severity)
        if self.destinations is not None:
            self.destinations.note(host, urlsplit(url).scheme or "https")
            if self.destinations.verdict(host) == "DANGER":
                findings.append(Finding("dangerous_destination", "high", "destination", host, host))
        if not findings:
            return
        blocked = self.settings.mode == "block"
        event = LeakEvent(
            host, method.upper(), url.split("?", 1)[0], tuple(findings), self.settings.mode, blocked, library
        )
        self.report(event)
        if blocked:
            raise DataLeakBlocked(event)

    def check_destination(self, host: str) -> None:
        """Raw sockets: only the destination is known. Blocks known-dangerous hosts in block mode."""
        if _context.is_internal() or self.allowed_host(host.lower()):
            return
        if self.destinations is None:
            return
        self.destinations.note(host.lower())
        if self.destinations.verdict(host.lower()) == "DANGER" and self.settings.mode == "block":
            finding = Finding("dangerous_destination", "high", "destination", host, host)
            event = LeakEvent(host, "CONNECT", host, (finding,), "block", True, "socket")
            self.report(event)
            raise DataLeakBlocked(event)

    # -- telling the developer ---------------------------------------------------------------

    def report(self, event: LeakEvent) -> None:
        with self._lock:
            self.settings.events.append(event)
        level = logging.ERROR if event.blocked else logging.WARNING
        log.log(level, event.message)
        if self.settings.mode != "log":
            self.notice(event.message)
        if self.settings.on_event is not None:
            try:
                self.settings.on_event(event)
            except Exception:
                log.exception("on_event callback failed")

    def notice(self, text: str) -> None:
        stream = self.settings.stream or sys.stderr
        with contextlib.suppress(Exception):  # a closed stream must never break the app
            print(text, file=stream, flush=True)


# ---------------------------------------------------------------------------------------------
# Hooks

_install_lock = threading.RLock()
_active: Optional[Guard] = None
_originals: Dict[Tuple[Any, str], Any] = {}


def active() -> Optional[Guard]:
    return _active


def _patch(owner: Any, name: str, make: Callable[[Any], Any]) -> None:
    key = (owner, name)
    if key in _originals:
        return
    original = getattr(owner, name)
    _originals[key] = original
    setattr(owner, name, make(original))


def _unpatch_all() -> None:
    for (owner, name), original in list(_originals.items()):
        setattr(owner, name, original)
    _originals.clear()


def _header_pairs(headers: Any) -> List[Tuple[str, str]]:
    if not headers:
        return []
    try:
        items = headers.items() if hasattr(headers, "items") else headers
        return [(str(k), v.decode("latin-1") if isinstance(v, bytes) else str(v)) for k, v in items]
    except Exception:
        return []


def _http_client_request(original: Any) -> Any:
    import http.client

    @functools.wraps(original)
    def request(
        self: Any, method: str, url: str, body: Any = None, headers: Any = None, *args: Any, **kwargs: Any
    ) -> Any:
        guard = _active
        if guard is not None:
            scheme = "https" if isinstance(self, http.client.HTTPSConnection) else "http"
            full = url if url.startswith(("http://", "https://")) else f"{scheme}://{self.host}{url}"
            host = urlsplit(full).hostname or self.host
            guard.inspect(
                library="http.client",
                method=method,
                url=full,
                host=host,
                headers=_header_pairs(headers),
                body=body,
            )
        return original(self, method, url, body, {} if headers is None else headers, *args, **kwargs)

    return request


def _urllib3_request(original: Any) -> Any:
    @functools.wraps(original)
    def request(
        self: Any, method: str, url: str, body: Any = None, headers: Any = None, *args: Any, **kwargs: Any
    ) -> Any:
        guard = _active
        if guard is not None:
            scheme = getattr(self, "scheme", None) or (
                "https" if getattr(self, "default_port", 80) == 443 else "http"
            )
            full = url if url.startswith(("http://", "https://")) else f"{scheme}://{self.host}{url}"
            host = urlsplit(full).hostname or self.host
            guard.inspect(
                library="urllib3",
                method=method,
                url=full,
                host=host,
                headers=_header_pairs(headers),
                body=body,
            )
        return original(self, method, url, body, headers, *args, **kwargs)

    return request


def _httpx_body(request: Any) -> Any:
    try:
        return request.content
    except Exception:  # a streaming body that has not been read: not read by us either
        return None


def _httpx_inspect(request: Any) -> None:
    guard = _active
    if guard is not None:
        guard.inspect(
            library="httpx",
            method=request.method,
            url=str(request.url),
            host=request.url.host,
            headers=_header_pairs(request.headers),
            body=_httpx_body(request),
        )


def _httpx_send(original: Any) -> Any:
    @functools.wraps(original)
    def send(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
        _httpx_inspect(request)
        return original(self, request, *args, **kwargs)

    return send


def _httpx_async_send(original: Any) -> Any:
    @functools.wraps(original)
    async def send(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
        _httpx_inspect(request)
        return await original(self, request, *args, **kwargs)

    return send


def _aiohttp_request(original: Any) -> Any:
    import json as _json
    from urllib.parse import urlencode

    @functools.wraps(original)
    async def _request(self: Any, method: str, str_or_url: Any, *args: Any, **kwargs: Any) -> Any:
        guard = _active
        if guard is not None:
            url = str(str_or_url)
            params = kwargs.get("params")
            if params:
                with contextlib.suppress(Exception):
                    url += ("&" if "?" in url else "?") + urlencode(params, doseq=True)
            body = kwargs.get("data")
            if kwargs.get("json") is not None:
                try:
                    body = _json.dumps(kwargs["json"])
                except Exception:
                    body = None
            elif isinstance(body, dict):
                body = urlencode(body, doseq=True)
            guard.inspect(
                library="aiohttp",
                method=method,
                url=url,
                host=urlsplit(url).hostname or "",
                headers=_header_pairs(kwargs.get("headers")),
                body=body,
            )
        return await original(self, method, str_or_url, *args, **kwargs)

    return _request


def _create_connection(original: Any) -> Any:
    @functools.wraps(original)
    def create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
        guard = _active
        if guard is not None and isinstance(address, tuple) and address:
            guard.check_destination(str(address[0]))
        return original(address, *args, **kwargs)

    return create_connection


def _install() -> None:
    import http.client

    _patch(http.client.HTTPConnection, "request", _http_client_request)
    _patch(socket, "create_connection", _create_connection)
    try:
        import urllib3.connection

        _patch(urllib3.connection.HTTPConnection, "request", _urllib3_request)
    except ImportError:
        pass
    try:
        import httpx

        _patch(httpx.Client, "send", _httpx_send)
        _patch(httpx.AsyncClient, "send", _httpx_async_send)
    except ImportError:
        pass
    try:
        import aiohttp

        _patch(aiohttp.ClientSession, "_request", _aiohttp_request)
    except ImportError:
        pass


def covered_libraries() -> List[str]:
    names = ["http.client", "urllib", "socket (destination only)"]
    for module, label in (("urllib3", "requests / urllib3"), ("httpx", "httpx"), ("aiohttp", "aiohttp")):
        try:
            __import__(module)
            names.append(label)
        except ImportError:
            pass
    return names


class Protection:
    """What ``protect()`` returns: ``.stop()``, ``.events``, and use as a context manager."""

    def __init__(self, guard: Guard) -> None:
        self.guard = guard

    @property
    def events(self) -> List[LeakEvent]:
        return list(self.guard.settings.events)

    def wait_for_destination_checks(self, timeout: float = 30) -> None:
        if self.guard.destinations is not None:
            self.guard.destinations.wait(timeout)

    def stop(self) -> None:
        global _active
        with _install_lock:
            if _active is self.guard:
                _active = None
                _unpatch_all()

    def __enter__(self) -> "Protection":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()


def protect(
    mode: str = "warn",
    allow_hosts: Iterable[str] = (),
    on_event: Optional[Callable[[LeakEvent], Any]] = None,
    check_destinations: bool = False,
    server: Optional[str] = None,
    api_key: Optional[str] = None,
    min_severity: str = "medium",
    stream: Any = None,
) -> Protection:
    """Start watching outgoing requests. Calling it again replaces the previous settings."""
    global _active
    settings = Settings(
        mode=mode,
        allow_hosts=tuple(allow_hosts),
        on_event=on_event,
        check_destinations=check_destinations,
        server=server or (default_server() if check_destinations else None),
        api_key=api_key,
        min_severity=min_severity,
        stream=stream,
    )
    guard = Guard(settings)
    with _install_lock:
        _install()
        _active = guard
    return Protection(guard)
