import asyncio

from redflagged.guard.egress_proxy import EgressProxy
from redflagged.guard.policy import JsonPolicy


async def _ask(policy: JsonPolicy, request: bytes) -> bytes:
    server = await asyncio.start_server(EgressProxy(policy).handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(request)
        await writer.drain()
        data = await asyncio.wait_for(reader.read(1024), timeout=5)
        writer.close()
        return data
    finally:
        server.close()
        await server.wait_closed()


def test_host_not_in_policy_is_blocked(capsys):
    reply = asyncio.run(
        _ask(JsonPolicy(), b"CONNECT evil.example:443 HTTP/1.1\r\nHost: evil.example\r\n\r\n")
    )
    assert reply.startswith(b"HTTP/1.1 403")
    assert '"allowed": false' in capsys.readouterr().out


def test_allowed_name_pointing_inside_is_blocked():
    reply = asyncio.run(
        _ask(
            JsonPolicy(allow_hosts=("localhost",)),
            b"GET http://localhost/ HTTP/1.1\r\nHost: localhost\r\n\r\n",
        )
    )
    assert reply.startswith(b"HTTP/1.1 403") and b"public address" in reply


def test_odd_ports_and_bad_requests_are_blocked():
    policy = JsonPolicy(allow_hosts=("example.com",))
    assert asyncio.run(_ask(policy, b"CONNECT example.com:22 HTTP/1.1\r\n\r\n")).startswith(b"HTTP/1.1 403")
    assert asyncio.run(_ask(policy, b"nonsense\r\n\r\n")).startswith(b"HTTP/1.1 400")
