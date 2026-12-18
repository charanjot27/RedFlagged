#!/usr/bin/env python3
"""The sandbox's only way out: a small HTTP / CONNECT forward proxy.

* resolves each host itself, refuses it unless every address is public, then connects to the
  address it checked (so a DNS answer cannot change between the check and the connection);
* writes one JSON line per connection: time, method, host, port, bytes each way, outcome;
* caps connections, bytes and time, so a sample cannot use us to attack others.

    python logging_proxy.py --listen 127.0.0.1:8899 --log /tmp/proxy.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import json
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

MAX_HEADER_BYTES = 64 * 1024
DEFAULT_MAX_CONNECTIONS = 64
DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # per connection, both ways together
DEFAULT_MAX_SECONDS = 120.0  # per connection
ALLOWED_PORTS = frozenset({80, 443, 8080, 8443})


def is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        mapped = addr.ipv4_mapped or addr.sixtofour
        if mapped is not None:
            return is_public_ip(str(mapped))
        if addr.teredo is not None:
            return False
    return bool(addr.is_global) and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


class Proxy:
    def __init__(
        self,
        log_path: Path | None,
        allow_private: frozenset[str] = frozenset(),
        max_connections: int = DEFAULT_MAX_CONNECTIONS,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_seconds: float = DEFAULT_MAX_SECONDS,
        allowed_ports: frozenset[int] = ALLOWED_PORTS,
    ) -> None:
        self.log_path = log_path
        self.allow_private = allow_private
        self.slots = asyncio.Semaphore(max_connections)
        self.max_bytes = max_bytes
        self.max_seconds = max_seconds
        self.allowed_ports = allowed_ports

    def log(self, **record: object) -> None:
        line = json.dumps({"t": round(time.time(), 3), **record}, ensure_ascii=False)
        if self.log_path is None:
            print(line, flush=True)
        else:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    async def resolve(self, host: str, port: int) -> str:
        """The single address we will connect to, or raise PermissionError."""
        if port not in self.allowed_ports and host not in self.allow_private:
            raise PermissionError(f"port {port} not allowed")
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = [str(info[4][0]) for info in infos]
        if not ips:
            raise PermissionError("no address")
        if host.lower() not in self.allow_private and not all(is_public_ip(ip) for ip in ips):
            raise PermissionError(f"non-public address for {host}")
        return ips[0]

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async with self.slots:
            started = time.monotonic()
            record: dict[str, object] = {"outcome": "error"}
            try:
                await asyncio.wait_for(self._serve(reader, writer, record), timeout=self.max_seconds)
            except TimeoutError:
                record["outcome"] = "time limit"
            except PermissionError as exc:
                record["outcome"] = f"blocked: {exc}"
                with contextlib.suppress(Exception):
                    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await writer.drain()
            except (OSError, ValueError, asyncio.IncompleteReadError) as exc:
                record["outcome"] = f"error: {type(exc).__name__}"
            finally:
                record["ms"] = int((time.monotonic() - started) * 1000)
                self.log(**record)
                with contextlib.suppress(Exception):
                    writer.close()

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, record: dict[str, object]
    ) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        if len(head) > MAX_HEADER_BYTES:
            raise ValueError("headers too large")
        request_line, *header_lines = head.decode("latin-1").split("\r\n")
        method, target, version = request_line.split(" ", 2)
        record.update(method=method)
        if method.upper() == "CONNECT":
            host, _, port_text = target.rpartition(":")
            host, port = host.strip("[]"), int(port_text)
            record.update(host=host, port=port)
            ip = await self.resolve(host, port)
            up_reader, up_writer = await asyncio.open_connection(ip, port)
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            await self._pipe(reader, writer, up_reader, up_writer, record)
            return
        parts = urlsplit(target)
        if parts.scheme != "http" or not parts.hostname:
            raise PermissionError("only absolute http:// URLs or CONNECT")
        host, port = parts.hostname, parts.port or 80
        record.update(host=host, port=port, path=(parts.path or "/")[:200])
        ip = await self.resolve(host, port)
        up_reader, up_writer = await asyncio.open_connection(ip, port)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        kept = [h for h in header_lines if h and not h.lower().startswith(("proxy-", "connection:"))]
        upstream_head = "\r\n".join([f"{method} {path} {version}", *kept, "Connection: close", "", ""])
        up_writer.write(upstream_head.encode("latin-1"))
        await self._pipe(reader, writer, up_reader, up_writer, record)

    async def _pipe(
        self,
        client_r: asyncio.StreamReader,
        client_w: asyncio.StreamWriter,
        up_r: asyncio.StreamReader,
        up_w: asyncio.StreamWriter,
        record: dict[str, object],
    ) -> None:
        counts = {"up": 0, "down": 0}

        async def copy(src: asyncio.StreamReader, dst: asyncio.StreamWriter, key: str) -> None:
            try:
                while chunk := await src.read(65536):
                    counts[key] += len(chunk)
                    if counts["up"] + counts["down"] > self.max_bytes:
                        raise PermissionError("byte limit")
                    dst.write(chunk)
                    await dst.drain()
            finally:
                with contextlib.suppress(Exception):
                    dst.close()

        try:
            await asyncio.gather(copy(client_r, up_w, "up"), copy(up_r, client_w, "down"))
            record["outcome"] = "ok"
        finally:
            record.update(bytes_up=counts["up"], bytes_down=counts["down"])


async def serve(listen: str, proxy: Proxy) -> None:
    host, _, port = listen.rpartition(":")
    server = await asyncio.start_server(proxy.handle, host or "127.0.0.1", int(port))
    async with server:
        await server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Red Flagged sandbox egress proxy")
    parser.add_argument("--listen", default="127.0.0.1:8899")
    parser.add_argument("--log", type=Path, default=None)
    parser.add_argument("--allow-private-host", action="append", default=[], help="tests only")
    parser.add_argument("--max-connections", type=int, default=DEFAULT_MAX_CONNECTIONS)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--max-seconds", type=float, default=DEFAULT_MAX_SECONDS)
    args = parser.parse_args(argv)
    proxy = Proxy(
        args.log,
        frozenset(h.lower() for h in args.allow_private_host),
        args.max_connections,
        args.max_bytes,
        args.max_seconds,
    )
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(args.listen, proxy))
    return 0


if __name__ == "__main__":
    sys.exit(main())
