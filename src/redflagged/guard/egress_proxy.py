"""Allow-list proxy for the agent's container: the only way out to the internet.

Handles HTTPS (CONNECT) and plain HTTP (absolute-form requests). Every decision comes from the
policy (``Policy.allows_host``) and is logged as one JSON line on stdout. Names that resolve to
private, loopback or link-local addresses are always refused.

Run:  python -m redflagged.guard.egress_proxy --policy policy.json --listen 0.0.0.0:3128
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
from urllib.parse import urlsplit

from redflagged.guard.policy import Policy, PolicyError, load_policy

MAX_HEAD = 16 * 1024
ALLOWED_PORTS = frozenset({80, 443})


def _log(**fields: object) -> None:
    print(json.dumps({"time": round(time.time(), 3), **fields}), flush=True)


async def _resolve_public(host: str, port: int) -> str | None:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_global:
            return str(ip)
    return None


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()


class EgressProxy:
    def __init__(self, policy: Policy) -> None:
        self.policy = policy

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15)
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        request_line = head.split(b"\r\n", 1)[0].decode("latin-1")
        parts = request_line.split(" ")
        if len(parts) != 3:
            await self._refuse(writer, 400, "?", 0, "bad request")
            return
        method, target, _version = parts
        if method == "CONNECT":
            host, _, port_s = target.rpartition(":")
            port = int(port_s) if port_s.isdigit() else 0
            await self._tunnel(reader, writer, host.strip("[]"), port, None)
        else:
            url = urlsplit(target)
            if url.scheme != "http" or not url.hostname:
                await self._refuse(writer, 400, url.hostname or "?", 0, "only absolute http:// URLs")
                return
            origin = (url.path or "/") + (f"?{url.query}" if url.query else "")
            rest = head.split(b"\r\n", 1)[1]
            first = f"{method} {origin} HTTP/1.1\r\n".encode("latin-1")
            await self._tunnel(reader, writer, url.hostname, url.port or 80, first + rest, method=method)

    async def _tunnel(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        host: str,
        port: int,
        forward: bytes | None,
        method: str = "CONNECT",
    ) -> None:
        if port not in ALLOWED_PORTS or not self.policy.allows_host(host):
            await self._refuse(writer, 403, host, port, "not allowed by policy", method)
            return
        ip = await _resolve_public(host, port)
        if ip is None:
            await self._refuse(writer, 403, host, port, "does not resolve to a public address", method)
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=15)
        except (TimeoutError, OSError):
            await self._refuse(writer, 502, host, port, "upstream unreachable", method)
            return
        _log(host=host, port=port, method=method, allowed=True)
        if forward is None:
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
        else:
            up_writer.write(forward)
            await up_writer.drain()
        await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))

    async def _refuse(
        self, writer: asyncio.StreamWriter, status: int, host: str, port: int, why: str, method: str = "?"
    ) -> None:
        _log(host=host, port=port, method=method, allowed=False, reason=why)
        body = f"Blocked by Red Flagged guard: {why}\n".encode()
        writer.write(
            f"HTTP/1.1 {status} Blocked\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        with contextlib.suppress(ConnectionError):
            await writer.drain()
        writer.close()


async def serve(policy: Policy, host: str, port: int) -> None:
    proxy = EgressProxy(policy)
    server = await asyncio.start_server(proxy.handle, host, port, limit=MAX_HEAD)
    async with server:
        await server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Allow-list egress proxy for the secret guard.")
    parser.add_argument("--policy", required=True)
    parser.add_argument("--listen", default="0.0.0.0:3128")
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
    except PolicyError as exc:
        print(f"policy error: {exc}", file=sys.stderr)
        return 2
    host, _, port = args.listen.rpartition(":")
    asyncio.run(serve(policy, host or "0.0.0.0", int(port)))  # noqa: S104
    return 0


if __name__ == "__main__":
    sys.exit(main())
