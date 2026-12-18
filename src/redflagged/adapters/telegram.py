"""Telegram Bot API over HTTPS with the standard library. Implements the Messenger port.

Messages are sent as plain text (no parse_mode), so text from a suspicious item can never be
rendered as a clickable formatted link by us.
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import urllib.error
import urllib.request
from typing import Any

from redflagged.application.ports import FileTooLarge, TransientError

API = "https://api.telegram.org"
MAX_TEXT = 4096


class TelegramError(Exception):
    pass


class FileTooBig(FileTooLarge):
    """Raised before downloading when Telegram reports a file over our limit."""


def _multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = "----redflagged" + secrets.token_hex(12)
    out = bytearray()
    for name, value in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for name, (filename, data) in files.items():
        ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        out += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode()
        out += data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class TelegramBot:
    def __init__(self, token: str, timeout: float = 30, max_file_bytes: int = 20 * 1024 * 1024) -> None:
        if not token:
            raise ValueError("a Telegram bot token is required")
        self._token = token
        self.timeout = timeout
        self.max_file_bytes = max_file_bytes

    def __repr__(self) -> str:
        return "TelegramBot(token=***)"

    # -- transport ------------------------------------------------------------------------

    def _request(self, url: str, data: bytes | None, content_type: str | None, timeout: float) -> bytes:
        headers = {"Content-Type": content_type} if content_type else {}
        if not url.startswith(API + "/"):
            raise ValueError("only the Telegram API host is allowed")
        req = urllib.request.Request(  # noqa: S310 - scheme and host checked above
            url, data=data, headers=headers, method="POST" if data is not None else "GET"
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https host
                body: bytes = resp.read()
                return body
        except urllib.error.HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                raise TransientError(f"telegram http {exc.code}") from exc
            detail = exc.read()[:300].decode("utf-8", "replace")
            raise TelegramError(f"telegram http {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise TransientError("telegram unreachable") from exc

    def call(self, method: str, http_timeout: float | None = None, **params: Any) -> Any:
        body = json.dumps({k: v for k, v in params.items() if v is not None}).encode()
        raw = self._request(
            f"{API}/bot{self._token}/{method}", body, "application/json", http_timeout or self.timeout
        )
        payload = json.loads(raw)
        if not payload.get("ok"):
            raise TelegramError(str(payload.get("description", "unknown error")))
        return payload["result"]

    def _upload(
        self, method: str, chat_id: str, field: str, filename: str, data: bytes, caption: str
    ) -> None:
        fields = {"chat_id": chat_id}
        if caption:
            fields["caption"] = caption[:1024]
        body, ctype = _multipart(fields, {field: (filename, data)})
        raw = self._request(f"{API}/bot{self._token}/{method}", body, ctype, max(self.timeout, 60))
        if not json.loads(raw).get("ok"):
            raise TelegramError(f"{method} failed")

    # -- Messenger ------------------------------------------------------------------------

    def send_text(self, chat_id: str, text: str) -> None:
        for start in range(0, max(len(text), 1), MAX_TEXT):
            self.call(
                "sendMessage",
                chat_id=chat_id,
                text=text[start : start + MAX_TEXT],
                link_preview_options={"is_disabled": True},
            )

    def send_video(self, chat_id: str, data: bytes, caption: str = "") -> None:
        self._upload("sendVideo", chat_id, "video", "evidence.mp4", data, caption)

    def send_audio(self, chat_id: str, data: bytes, caption: str = "") -> None:
        self._upload("sendAudio", chat_id, "audio", "answer.mp3", data, caption)

    # -- files, updates, webhook -----------------------------------------------------------

    def get_file(self, file_id: str) -> tuple[bytes, str]:
        info = self.call("getFile", file_id=file_id)
        size = int(info.get("file_size") or 0)
        if size > self.max_file_bytes:
            raise FileTooBig(size)
        path = str(info["file_path"])
        data = self._request(f"{API}/file/bot{self._token}/{path}", None, None, max(self.timeout, 60))
        if len(data) > self.max_file_bytes:
            raise FileTooBig(len(data))
        return data, path

    def get_updates(self, offset: int | None, timeout: int = 25) -> list[dict[str, Any]]:
        result = self.call(
            "getUpdates",
            http_timeout=timeout + 10,
            offset=offset,
            timeout=timeout,
            allowed_updates=["message"],
        )
        return list(result)

    def set_webhook(self, url: str, secret_token: str, allowed_updates: list[str] | None = None) -> None:
        self.call(
            "setWebhook",
            url=url,
            secret_token=secret_token,
            allowed_updates=allowed_updates or ["message"],
            drop_pending_updates=False,
            max_connections=40,
        )

    def delete_webhook(self) -> None:
        self.call("deleteWebhook")
