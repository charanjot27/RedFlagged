"""Shared test helpers: a local App with fakes (no network, no sandbox)."""

from __future__ import annotations

from dataclasses import replace

from redflagged.adapters.console_messenger import RecordingMessenger
from redflagged.adapters.memory_store import InMemoryStore
from redflagged.bootstrap import App, build_local
from redflagged.config import Settings


class FakeFiles:
    def __init__(self, files=None):
        self.files = dict(files or {})
        self.calls = []

    def get_file(self, file_id):
        self.calls.append(file_id)
        return self.files[file_id], f"documents/{file_id}"


def make_app(tmp_path, **settings) -> App:
    base = Settings(local_data_dir=str(tmp_path), local_store="memory", fingerprint_key="f" * 32)
    app = build_local(
        replace(base, **settings),
        messenger=RecordingMessenger(),
        store=InMemoryStore(),
        background=False,
        use_sandbox=False,
    )
    app.extras["files"] = FakeFiles()
    assert app.conversation is not None
    app.conversation.files = app.extras["files"]
    return app


def update(update_id, text=None, user=7, chat_type="private", **message):
    msg = {"chat": {"id": user, "type": chat_type}, "from": {"id": user, "language_code": "en"}, **message}
    if text is not None:
        msg["text"] = text
    return {"update_id": update_id, "message": msg}
