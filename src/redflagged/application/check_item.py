"""The main use case: one forwarded item, from fingerprint to reply.

submit():  memory first (fastest, cheapest) -> claim the fingerprint so that two people sending
           the same new item at once trigger only one check -> start the manager.
finish():  save evidence -> rules decide -> remember the result -> reply to everyone waiting.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from redflagged.application import wording
from redflagged.application.ports import (
    BlobStore,
    ImageText,
    Messenger,
    PersonalDataFinder,
    Store,
    Workflow,
)
from redflagged.application.privacy import find_personal_data
from redflagged.application.reply import Outcome, ReplyService
from redflagged.application.screenshot import read_screenshot
from redflagged.domain.evidence import CheckResult, Strength
from redflagged.domain.items import CheckName, Item, ItemKind, checks_for, item_from_dict, item_to_dict
from redflagged.domain.retention import JOB_TTL, is_still_valid, result_ttl
from redflagged.domain.verdict import RULES_VERSION, Verdict, decide, deciding_evidence

log = logging.getLogger(__name__)

CLAIM_TTL = 15 * 60  # a running job holds its fingerprint for at most this long


def new_job_id() -> str:
    return "job_" + uuid.uuid4().hex[:20]


@dataclass(frozen=True)
class Submission:
    job_id: str
    outcome: Outcome | None = None
    cached: bool = False
    joined_running_job: bool = False


@dataclass(frozen=True)
class ChatRef:
    """Who to answer. ``channel`` is "telegram" (pushed) or "api" (the client polls)."""

    channel: str
    address: str
    language: str = "en"

    def encode(self) -> str:
        return f"{self.channel}|{self.address}|{self.language}"

    @classmethod
    def decode(cls, raw: str) -> ChatRef:
        channel, address, language = [*raw.split("|"), "", "", "en"][:3]
        return cls(channel=channel, address=address, language=language or "en")


@dataclass
class CheckItemService:
    store: Store
    workflow: Workflow
    reply: ReplyService
    messenger: Messenger | None
    blobs: BlobStore | None
    model_version: str
    clock: Callable[[], float] = time.time
    new_id: Callable[[], str] = new_job_id
    delete_originals: bool = True
    screenshot_reader: ImageText | None = None
    #: Optional checks whose service is switched on (e.g. Rekognition, GuardDuty); others are never routed.
    optional_checks: frozenset[CheckName] = frozenset()
    #: Extra personal-data finder for privacy notes (Amazon Comprehend PII); rules always run.
    personal_data: PersonalDataFinder | None = None
    _sent: set[tuple[str, str]] = field(default_factory=set, repr=False)

    # -- submit ---------------------------------------------------------------------------

    def submit(self, item: Item, fingerprint: str, chat: ChatRef | None = None) -> Submission:
        saved = self.store.find(fingerprint)
        if saved and is_still_valid(saved, self.clock(), self.model_version):
            outcome = Outcome.from_dict(saved["outcome"])
            if item.blob_key and self.blobs and self.delete_originals:
                self._delete_blob(item.blob_key)
            return Submission(job_id=outcome.job_id, outcome=outcome, cached=True)

        job_id = self.new_id()
        item = replace(item, extra={**item.extra, "job_id": job_id})
        running = self.store.claim(fingerprint, job_id, CLAIM_TTL)
        if running is not None:
            if chat is not None:
                self.store.add_waiter(running, chat.encode())
            if item.blob_key and self.blobs and self.delete_originals:
                self._delete_blob(item.blob_key)
            return Submission(job_id=running, joined_running_job=True)

        if self.screenshot_reader is not None and self.blobs is not None:
            item = read_screenshot(item, self.blobs, self.screenshot_reader)
        names = checks_for(item, self.optional_checks)
        self.store.create_job(
            job_id,
            {
                "status": "RUNNING",
                "fingerprint": fingerprint,
                "item": item_to_dict(item),
                "checks": [n.value for n in names],
                "created_at": self.clock(),
            },
            JOB_TTL,
        )
        if chat is not None:
            self.store.add_waiter(job_id, chat.encode())
        try:
            self.workflow.start(job_id, item, [n.value for n in names])
        except Exception:
            log.exception("could not start the manager for %s", job_id)
            self.finish(job_id, [CheckResult.failed(n.value, "could not start") for n in names])
        return Submission(job_id=job_id)

    # -- finish ---------------------------------------------------------------------------

    def finish(self, job_id: str, results: Sequence[CheckResult]) -> Outcome:
        job = self.store.get_job(job_id)
        if job is None:
            raise LookupError(f"unknown job {job_id}")
        if job.get("status") == "DONE" and job.get("outcome"):
            return Outcome.from_dict(job["outcome"])  # finishing twice is harmless

        item = item_from_dict(job["item"])
        expected = [CheckName(n) for n in job.get("checks", [])]
        results = _fill_missing(list(results), expected)

        for r in results:
            self.store.save_evidence(job_id, r.to_dict(job_id), JOB_TTL)

        verdict = decide(results)
        news_check = CheckName.NEWS.value
        is_news = (
            item.kind is ItemKind.TEXT
            and news_check in {r.check for r in results}
            and not any(
                e.strength is not Strength.CLUE for r in results if r.check != news_check for e in r.evidence
            )
        )
        video_key = next((r.video_key for r in results if r.video_key), None)
        artifacts: dict[str, str] = {}
        for r in results:
            artifacts.update({f"{r.check}.{k}": v for k, v in r.artifacts.items()})
        outcome = Outcome(
            job_id=job_id,
            kind=item.kind,
            verdict=verdict,
            reasons=tuple(deciding_evidence(results)),
            rules_version=RULES_VERSION,
            model_version=self.model_version,
            checked_at=self.clock(),
            is_news=is_news,
            fact_checked_false=any(
                e.strength is Strength.STRONG for r in results if r.check == news_check for e in r.evidence
            ),
            failed_checks=tuple(r.check for r in results if not r.completed),
            video_key=video_key,
            artifacts=artifacts,
            privacy_notes=self._privacy_notes(item),
        )

        fingerprint = str(job.get("fingerprint", ""))
        ttl = result_ttl(verdict, item.kind)
        if ttl and fingerprint:
            self.store.save(
                fingerprint,
                {
                    "job_id": job_id,
                    "outcome": outcome.to_dict(),
                    "rules_version": RULES_VERSION,
                    "model_version": self.model_version,
                    "expires_at": self.clock() + ttl,
                },
                ttl,
            )
        self.store.update_job(job_id, {"status": "DONE", "outcome": outcome.to_dict()})
        if fingerprint:
            self.store.release(fingerprint, job_id)
        if item.blob_key and self.blobs and self.delete_originals:
            self._delete_blob(item.blob_key)
        self.notify(job_id, outcome)
        return outcome

    # -- reply ----------------------------------------------------------------------------

    def notify(self, job_id: str, outcome: Outcome) -> None:
        for raw in self.store.waiters(job_id):
            try:
                self.deliver(ChatRef.decode(raw), outcome)
            except Exception:
                log.exception("could not deliver %s", job_id)

    def deliver(self, chat: ChatRef, outcome: Outcome) -> None:
        if chat.channel != "telegram" or self.messenger is None:
            return  # API clients read GET /v1/checks/{id}
        key = (chat.address, outcome.job_id)
        if key in self._sent:
            return
        self._sent.add(key)
        reply = self.reply.compose(outcome, chat.language)
        self.messenger.send_text(chat.address, reply.text)
        if reply.video_key and self.blobs is not None:
            try:
                self.messenger.send_video(
                    chat.address,
                    self.blobs.get(reply.video_key),
                    wording.message("video_caption", chat.language),
                )
            except Exception:
                log.exception("could not send evidence video")
        if reply.audio:
            try:
                self.messenger.send_audio(chat.address, reply.audio)
            except Exception:
                log.exception("could not send voice reply")

    def result(self, job_id: str) -> dict[str, object] | None:
        job = self.store.get_job(job_id)
        if job is None:
            return None
        return {
            "job_id": job_id,
            "status": job.get("status"),
            "outcome": job.get("outcome"),
            "evidence": self.store.evidence(job_id) if job.get("status") == "DONE" else [],
        }

    def _privacy_notes(self, item: Item) -> tuple[str, ...]:
        """Personal data the person should not forward. Never part of the verdict; never fails it."""
        text = "\n".join(t for t in (item.text, item.caption) if t)
        try:
            return find_personal_data(text, self.personal_data)
        except Exception:
            log.exception("privacy notes failed")
            return ()

    def _delete_blob(self, key: str) -> None:
        try:
            assert self.blobs is not None
            self.blobs.delete(key)
        except Exception:
            log.exception("could not delete original %s", key)


def _fill_missing(results: list[CheckResult], expected: Sequence[CheckName]) -> list[CheckResult]:
    """A check that never reported is a failed check: it must never look like a good result."""
    have = {r.check for r in results}
    for name in expected:
        if name.value not in have:
            results.append(CheckResult.failed(name.value, "no result received"))
    return results


__all__ = ["ChatRef", "CheckItemService", "Submission", "Verdict", "new_job_id"]
