"""Component 11: one Telegram update, from raw JSON to a submitted check or a command reply.

Never logs message text, OTPs or phone numbers: only update ids and item kinds.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from redflagged.application import wording
from redflagged.application.check_item import ChatRef, CheckItemService
from redflagged.application.language import pick_language
from redflagged.application.ports import (
    BlobStore,
    FileSource,
    FileTooLarge,
    LanguageDetector,
    Messenger,
    Store,
)
from redflagged.domain.fingerprint import (
    file_fingerprint,
    keyed_hash,
    link_fingerprint,
    number_fingerprint,
    text_fingerprint,
)
from redflagged.domain.items import Item, ItemKind, extract_urls
from redflagged.domain.retention import NUMBER_REPORT_TTL, UPDATE_SEEN_TTL

log = logging.getLogger(__name__)

APK_MIME = "application/vnd.android.package-archive"
APK_EXTENSIONS = (".apk", ".xapk", ".apks")
TOOL_EXTENSIONS = (
    ".zip",
    ".tgz",
    ".tar.gz",
    ".tar",
    ".js",
    ".mjs",
    ".ts",
    ".py",
    ".sh",
    ".md",
    ".json",
    ".toml",
)
_LANG_CODES = {"hi": "hi", "pa": "pa", "en": "en"}


class Unsupported(Exception):
    """The message is something we do not check (voice notes, stickers, contacts...)."""


@dataclass(frozen=True)
class _Incoming:
    """A file attached to a message, before download."""

    file_id: str
    kind: ItemKind
    filename: str
    mime: str
    size_bytes: int


@dataclass
class Conversation:
    service: CheckItemService
    store: Store
    messenger: Messenger
    blobs: BlobStore
    files: FileSource
    fingerprint_key: bytes
    max_file_bytes: int = 20 * 1024 * 1024
    checks_per_hour: int = 20
    daily_budget: int = 5000
    clock: Callable[[], float] = time.time
    language_detector: LanguageDetector | None = None

    # -- entry ----------------------------------------------------------------------------

    def handle_update(self, update: Mapping[str, Any]) -> None:
        update_id = update.get("update_id")
        if update_id is None or not self.store.first_time(f"update:{update_id}", UPDATE_SEEN_TTL):
            log.info("ignoring repeated update %s", update_id)
            return
        msg = update.get("message")
        if not isinstance(msg, Mapping):
            return
        chat = msg.get("chat") or {}
        if chat.get("type") != "private":
            return  # we only work in private chats: never read group conversations
        user_id = str((msg.get("from") or {}).get("id") or chat.get("id"))
        chat_id = str(chat["id"])
        profile = self.store.get_user(user_id)
        chosen = (profile or {}).get("language")
        if chosen:
            language = wording.lang(chosen)
        else:  # not chosen yet: answer in the message's own language (script, then Amazon Comprehend)
            text = str(msg.get("text") or msg.get("caption") or "")
            language = wording.lang(pick_language(text, self.language_detector, self._guess_language(msg)))

        text = str(msg.get("text") or "")
        if text.startswith("/"):
            self._command(text, user_id, chat_id, profile, language)
            return
        if not profile or not profile.get("consent_at"):
            self.messenger.send_text(chat_id, wording.message("need_consent", language))
            return
        self._check(msg, user_id, chat_id, language)

    # -- commands -------------------------------------------------------------------------

    def _command(
        self, text: str, user_id: str, chat_id: str, profile: Mapping[str, Any] | None, language: str
    ) -> None:
        command, _, arg = text.partition(" ")
        command = command.split("@", 1)[0].lower()

        def say(key: str, **kw: object) -> None:
            self.messenger.send_text(chat_id, wording.message(key, language, **kw))

        if command in ("/start", "/help"):
            say("welcome")
        elif command == "/agree":
            self.store.save_user(
                user_id, {**(profile or {}), "language": language, "consent_at": int(self.clock())}
            )
            say("consent_ok")
        elif command == "/delete":
            self.store.delete_user(user_id)
            say("deleted")
        elif command == "/language":
            say("language_menu")
        elif command.startswith("/lang_") and command[6:] in wording.LANGUAGES:
            language = command[6:]
            self.store.save_user(user_id, {**(profile or {}), "language": language})
            say("language_set")
        elif command == "/report":
            self._report(arg, user_id, profile, say)
        else:
            say("welcome")

    def _report(
        self, number: str, user_id: str, profile: Mapping[str, Any] | None, say: Callable[..., None]
    ) -> None:
        digits = "".join(ch for ch in number if ch.isdigit())
        if not profile or not profile.get("consent_at"):
            say("need_consent")
            return
        if len(digits) < 8 or len(digits) > 15:
            say("report_usage")
            return
        # One report per person per number (keyed hashes, never the raw number), and we only show
        # a count: reports alone never block a number, which protects against false reporting.
        reporter = keyed_hash(self.fingerprint_key, f"reporter:{user_id}")
        count = self.store.report(
            number_fingerprint(self.fingerprint_key, digits), reporter, NUMBER_REPORT_TTL
        )
        say("report_thanks", count=count)

    # -- checks ---------------------------------------------------------------------------

    def _check(self, msg: Mapping[str, Any], user_id: str, chat_id: str, language: str) -> None:
        try:
            incoming = self._attachment(msg)
            if incoming is None and not msg.get("text"):
                raise Unsupported
        except Unsupported:
            self.messenger.send_text(chat_id, wording.message("unsupported", language))
            return

        if incoming is not None and incoming.size_bytes > self.max_file_bytes:
            self._too_big(chat_id, language, incoming.size_bytes)
            return
        if not self.store.allow(f"user:{user_id}", self.checks_per_hour, 3600) or not self.store.allow(
            "global:daily", self.daily_budget, 86400
        ):
            self.messenger.send_text(chat_id, wording.message("rate_limited", language))
            return

        if incoming is None:
            item, fingerprint = self._text_item(str(msg["text"]), language)
        else:
            try:
                data, _ = self.files.get_file(incoming.file_id)
            except FileTooLarge as exc:
                self._too_big(chat_id, language, exc.size_bytes)
                return
            if len(data) > self.max_file_bytes:
                self._too_big(chat_id, language, len(data))
                return
            key = f"incoming/{uuid.uuid4().hex}{_suffix(incoming.filename)}"
            self.blobs.put(key, data, incoming.mime or "application/octet-stream")
            caption = str(msg.get("caption") or "") or None
            item = Item(
                kind=incoming.kind,
                blob_key=key,
                filename=incoming.filename,
                mime=incoming.mime,
                size_bytes=len(data),
                caption=caption,
                declared_purpose=caption if incoming.kind is ItemKind.TOOL else None,
                language=language,
            )
            fingerprint = file_fingerprint(data)

        log.info("checking item kind=%s", item.kind.value)
        submission = self.service.submit(item, fingerprint, ChatRef("telegram", chat_id, language))
        if submission.cached and submission.outcome is not None:
            self.service.deliver(ChatRef("telegram", chat_id, language), submission.outcome)
        elif (self.store.get_job(submission.job_id) or {}).get("status") != "DONE":
            # Skip "Checking…" when the answer has already been sent (e.g. a fast local run).
            self.messenger.send_text(chat_id, wording.message("checking", language))

    def _text_item(self, text: str, language: str) -> tuple[Item, str]:
        urls = extract_urls(text)
        if urls:
            rest = text
            for url in urls:
                rest = rest.replace(url, " ")
            if len(rest.split()) < 4:  # the message is essentially just a link
                return Item(kind=ItemKind.LINK, url=urls[0], language=language), link_fingerprint(
                    self.fingerprint_key, urls[0]
                )
            return (
                Item(kind=ItemKind.TEXT, text=text, url=urls[0], language=language),
                text_fingerprint(self.fingerprint_key, text),
            )
        return Item(kind=ItemKind.TEXT, text=text, language=language), text_fingerprint(
            self.fingerprint_key, text
        )

    def _attachment(self, msg: Mapping[str, Any]) -> _Incoming | None:
        if msg.get("photo"):
            sizes = [p for p in msg["photo"] if isinstance(p, Mapping)]
            best = max(sizes, key=lambda p: (p.get("width", 0) * p.get("height", 0), p.get("file_size", 0)))
            return _Incoming(
                str(best["file_id"]),
                ItemKind.PHOTO,
                "photo.jpg",
                "image/jpeg",
                int(best.get("file_size") or 0),
            )
        for field in ("video", "animation", "video_note"):
            if msg.get(field):
                v = msg[field]
                return _Incoming(
                    str(v["file_id"]),
                    ItemKind.VIDEO,
                    str(v.get("file_name") or "video.mp4"),
                    str(v.get("mime_type") or "video/mp4"),
                    int(v.get("file_size") or 0),
                )
        doc = msg.get("document")
        if doc:
            name = str(doc.get("file_name") or "file")
            mime = str(doc.get("mime_type") or "")
            lower = name.lower()
            if mime == APK_MIME or lower.endswith(APK_EXTENSIONS):
                kind = ItemKind.APP
            elif mime.startswith("image/"):
                kind = ItemKind.PHOTO
            elif mime.startswith("video/"):
                kind = ItemKind.VIDEO
            elif lower.endswith(TOOL_EXTENSIONS):
                kind = ItemKind.TOOL
            else:
                raise Unsupported
            return _Incoming(str(doc["file_id"]), kind, name, mime, int(doc.get("file_size") or 0))
        if any(msg.get(f) for f in ("voice", "audio", "sticker", "contact", "location", "poll")):
            raise Unsupported
        return None

    def _too_big(self, chat_id: str, language: str, size: int) -> None:
        self.messenger.send_text(
            chat_id,
            wording.message(
                "too_big",
                language,
                size_mb=round(size / 1_048_576, 1),
                limit_mb=self.max_file_bytes // 1_048_576,
            ),
        )

    @staticmethod
    def _guess_language(msg: Mapping[str, Any]) -> str:
        code = str((msg.get("from") or {}).get("language_code") or "en").split("-")[0]
        return _LANG_CODES.get(code, "en")


def _suffix(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".tar.gz"):
        return ".tar.gz"
    suffix = PurePosixPath(lower).suffix
    return suffix if suffix.isascii() and len(suffix) <= 6 and suffix[1:].isalnum() else ""
