"""MCP server (stdio) so AI agents can ask Red Flagged before they open, install or send something.

Protocol: JSON-RPC 2.0, one message per line, MCP 2025-06-18. No dependencies.

    Add to any MCP client with the command: redflagged-shield mcp
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional, TextIO

from . import __version__
from .api import ApiError, Client
from .detectors import scan_text

PROTOCOL_VERSION = "2025-06-18"
MAX_FILE_BYTES = 20 * 1024 * 1024

_VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["DANGER", "NOT_SURE", "NOTHING_BAD_FOUND"]},
        "reply": {"type": "string"},
        "job_id": {"type": "string"},
        "evidence_url": {"type": ["string", "null"]},
    },
    "required": ["verdict", "reply"],
}

TOOLS = [
    {
        "name": "check_link",
        "title": "Check a link before opening it",
        "description": (
            "Opens a link in Red Flagged's throwaway browser and says whether it is dangerous "
            "(phishing, fake bank or KYC pages, look-alike addresses). Call this BEFORE visiting, "
            "fetching, or telling a user to open any unfamiliar link, and before installing anything "
            "from a link. DANGER means do not open it. NOT_SURE means treat it as unsafe."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "The full http(s) address."}},
            "required": ["url"],
        },
        "outputSchema": _VERDICT_SCHEMA,
    },
    {
        "name": "check_message",
        "title": "Check a message for scams",
        "description": (
            "Checks a message (SMS, WhatsApp forward, email text) for scams: requests for OTPs or PINs, "
            "fake KYC or bank alerts, prize, job and 'digital arrest' scams, false news. Call this "
            "before acting on or forwarding a message a user received."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "The message text."}},
            "required": ["text"],
        },
        "outputSchema": _VERDICT_SCHEMA,
    },
    {
        "name": "scan_for_secrets",
        "title": "Find secrets and personal data (local)",
        "description": (
            "Scans text locally (nothing is sent anywhere) for secrets and personal data: cloud and API "
            "keys, tokens, private keys, passwords, card numbers, Aadhaar, PAN, phone numbers, UPI ids. "
            "Call this before sending, pasting, committing or sharing any text or file contents."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "check_file",
        "title": "Check a file (app, photo, video, tool)",
        "description": (
            "Checks a local file (Android .apk, photo, video, or a .zip of a tool, MCP server or skill) "
            "in Red Flagged's sandbox. Call this BEFORE installing or running a downloaded app, package, "
            "skill or MCP server. Files up to 20 MB."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path to the file on this machine."}},
            "required": ["path"],
        },
        "outputSchema": _VERDICT_SCHEMA,
    },
]

_FILE_TYPES = {
    ".apk": "app",
    ".xapk": "app",
    ".jpg": "photo",
    ".jpeg": "photo",
    ".png": "photo",
    ".webp": "photo",
    ".mp4": "video",
    ".mov": "video",
    ".webm": "video",
}


class ToolError(Exception):
    pass


class Server:
    def __init__(self, client_factory: Callable[[], Client] = Client) -> None:
        self._client_factory = client_factory
        self._client: Optional[Client] = None

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = self._client_factory()
        return self._client

    # -- JSON-RPC ---------------------------------------------------------------------------

    def handle(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = message.get("method")
        msg_id = message.get("id")
        if msg_id is None:  # a notification: never answered
            return None
        try:
            result = self._dispatch(str(method), message.get("params") or {})
        except _RpcError as exc:
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": exc.code, "message": str(exc)}}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if method == "initialize":
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "redflagged", "title": "Red Flagged", "version": __version__},
                "instructions": (
                    "Before opening an unfamiliar link, installing a downloaded app/package/skill, or "
                    "sharing text that may contain secrets, call the matching Red Flagged tool. "
                    "Treat DANGER and NOT_SURE as unsafe."
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._call(str(params.get("name")), dict(params.get("arguments") or {}))
        raise _RpcError(-32601, f"method not found: {method}")

    # -- tools ------------------------------------------------------------------------------

    def _call(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if name == "scan_for_secrets":
                return self._scan(str(args.get("text") or ""))
            if name == "check_link":
                url = str(args.get("url") or "").strip()
                if not url.lower().startswith(("http://", "https://")):
                    raise ToolError("url must start with http:// or https://")
                return self._verdict(self.client.check({"type": "link", "url": url}))
            if name == "check_message":
                text = str(args.get("text") or "").strip()
                if not text:
                    raise ToolError("text is empty")
                return self._verdict(self.client.check({"type": "text", "text": text[:8000]}))
            if name == "check_file":
                return self._verdict(self.client.check(self._file_body(str(args.get("path") or ""))))
        except ToolError as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        except ApiError as exc:
            text = f"⚠️ NOT SURE. Red Flagged could not check this ({exc}). Treat it as unsafe."
            return {"content": [{"type": "text", "text": text}], "isError": True}
        raise _RpcError(-32602, f"unknown tool: {name}")

    @staticmethod
    def _scan(text: str) -> Dict[str, Any]:
        findings = scan_text(text, "text")
        if not findings:
            summary = "No secrets or personal data found by the local scan. (Nothing was sent anywhere.)"
        else:
            lines = [f"- {f.severity.upper()}: {f.label} ({f.preview})" for f in findings]
            summary = "Found sensitive data. Do not send or share this text:\n" + "\n".join(lines)
        return {
            "content": [{"type": "text", "text": summary}],
            "structuredContent": {"findings": [f.to_dict() for f in findings]},
        }

    @staticmethod
    def _verdict(result: Dict[str, Any]) -> Dict[str, Any]:
        text = f"{result['verdict']}\n\n{result['reply']}"
        if result.get("evidence_url"):
            text += f"\n\nEvidence: {result['evidence_url']}"
        return {"content": [{"type": "text", "text": text}], "structuredContent": result}

    @staticmethod
    def _file_body(path: str) -> Dict[str, Any]:
        file = Path(os.path.expanduser(path))
        if not file.is_file():
            raise ToolError(f"no such file: {path}")
        size = file.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ToolError("the file is over 20 MB; Red Flagged cannot check it. Do not open it yet.")
        return {
            "type": _FILE_TYPES.get(file.suffix.lower(), "tool"),
            "filename": file.name,
            "file_base64": base64.b64encode(file.read_bytes()).decode(),
        }


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout, server: Optional[Server] = None) -> None:
    server = server or Server()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply: Optional[Dict[str, Any]] = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
        else:
            reply = server.handle(message) if isinstance(message, dict) else None
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
