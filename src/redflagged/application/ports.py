"""Interfaces the application needs. Adapters implement them (DynamoDB, S3, Telegram, Bedrock...)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from redflagged.domain.items import Item


class TransientError(Exception):
    """A temporary fault (throttling, network blip). The manager retries these, at most twice."""


class FileTooLarge(Exception):
    """A file is over the size we can download or check."""

    def __init__(self, size_bytes: int) -> None:
        super().__init__(f"file is {size_bytes} bytes")
        self.size_bytes = size_bytes


# --- memory (component 13) -------------------------------------------------------------------


class ResultCache(Protocol):
    def find(self, fingerprint: str) -> dict[str, Any] | None: ...
    def save(self, fingerprint: str, result: dict[str, Any], ttl_seconds: int) -> None: ...

    def claim(self, fingerprint: str, job_id: str, ttl_seconds: int) -> str | None:
        """Start work on a new item. Returns None if we own it, else the job id already running."""
        ...

    def release(self, fingerprint: str, job_id: str) -> None: ...


class JobStore(Protocol):
    def create_job(self, job_id: str, meta: dict[str, Any], ttl_seconds: int) -> None: ...
    def get_job(self, job_id: str) -> dict[str, Any] | None: ...
    def update_job(self, job_id: str, fields: dict[str, Any]) -> None: ...
    def add_waiter(self, job_id: str, chat_ref: str) -> None: ...
    def waiters(self, job_id: str) -> list[str]: ...
    def save_evidence(self, job_id: str, result: dict[str, Any], ttl_seconds: int) -> None: ...
    def evidence(self, job_id: str) -> list[dict[str, Any]]: ...


class UserStore(Protocol):
    def get_user(self, user_id: str) -> dict[str, Any] | None: ...
    def save_user(self, user_id: str, profile: dict[str, Any]) -> None: ...
    def delete_user(self, user_id: str) -> None: ...


class Dedup(Protocol):
    def first_time(self, key: str, ttl_seconds: int) -> bool:
        """True the first time ``key`` is seen within ``ttl_seconds``; atomic."""
        ...


class RateLimiter(Protocol):
    def allow(self, key: str, limit: int, window_seconds: int) -> bool: ...


class NumberReports(Protocol):
    def report(self, number_fp: str, reporter_fp: str, ttl_seconds: int) -> int:
        """Count one report per reporter. Returns the number of distinct reporters."""
        ...

    def count(self, number_fp: str) -> int: ...


class ApiKeys(Protocol):
    def lookup(self, key_hash: str) -> dict[str, Any] | None: ...
    def add_api_key(self, key_hash: str, client: dict[str, Any]) -> None: ...


class CallStates(Protocol):
    """Live-call text window (never audio)."""

    def get_call_state(self, connection_id: str) -> dict[str, Any] | None: ...
    def save_call_state(self, connection_id: str, state: dict[str, Any], ttl_seconds: int) -> None: ...
    def delete_call_state(self, connection_id: str) -> None: ...


class FeedbackStore(Protocol):
    """User reports that a result was wrong. They go to human review, never straight into training."""

    def save_feedback(self, job_id: str, feedback: dict[str, Any], ttl_seconds: int) -> None: ...


class Store(
    ResultCache,
    JobStore,
    UserStore,
    Dedup,
    RateLimiter,
    NumberReports,
    ApiKeys,
    CallStates,
    FeedbackStore,
    Protocol,
):
    """One adapter usually implements all of memory (one DynamoDB table)."""


# --- files ---------------------------------------------------------------------------------


class BlobStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def presign_get(self, key: str, seconds: int = 600) -> str: ...
    def presign_put(self, key: str, seconds: int = 900, content_type: str | None = None) -> str: ...


# --- people-facing -------------------------------------------------------------------------


class FileSource(Protocol):
    def get_file(self, file_id: str) -> tuple[bytes, str]:
        """Download a file. Returns (bytes, remote path). Raises FileTooLarge."""
        ...


class Messenger(Protocol):
    def send_text(self, chat_id: str, text: str) -> None: ...
    def send_video(self, chat_id: str, data: bytes, caption: str = "") -> None: ...
    def send_audio(self, chat_id: str, data: bytes, caption: str = "") -> None: ...


class Explainer(Protocol):
    """Rewrites reasons in simple words. Receives the verdict and evidence, never asked to judge."""

    def explain(self, verdict: str, reasons: Sequence[str], language: str, kind: str) -> str: ...


class Speaker(Protocol):
    def speak(self, text: str, language: str) -> bytes: ...


# --- models and outside knowledge ----------------------------------------------------------


class TextModel(Protocol):
    version: str

    def score(self, text: str) -> dict[str, float]:
        """Label -> score in [0, 1]. Labels: normal, bank_kyc, prize, job, threat, delivery,
        family_emergency, other_scam. Scores are not probabilities; thresholds are set on validation."""
        ...


@dataclass(frozen=True)
class FactCheckHit:
    claim: str
    rating: str
    publisher: str
    publisher_site: str
    url: str
    language: str = ""
    date: str = ""


class FactCheckSearch(Protocol):
    def search(self, claim: str, language: str) -> list[FactCheckHit]: ...


class ClaimExtractor(Protocol):
    def extract(self, text: str, language: str) -> str | None: ...


class StanceModel(Protocol):
    def stance(self, claim: str, fact_check_claim: str) -> tuple[str, float]:
        """Returns ("agree" | "disagree" | "unrelated", confidence) for whether the two talk about
        the same thing. Used to make sure a fact-check is about *this* claim."""
        ...


class DomainAge(Protocol):
    def age_days(self, domain: str) -> int | None: ...


@dataclass(frozen=True)
class IndexedPhoto:
    photo_id: str
    phash: str
    image_key: str
    date: str
    place: str
    source_url: str
    caption: str = ""
    rating: str = ""
    vector: tuple[float, ...] = field(default_factory=tuple)


class PhotoIndex(Protocol):
    def candidates(
        self, phash: str, vector: Sequence[float] | None, limit: int = 5
    ) -> list[IndexedPhoto]: ...
    def image(self, photo: IndexedPhoto) -> bytes: ...


class ImageText(Protocol):
    """Reads the words in a picture (OCR), e.g. a screenshot of a forwarded message."""

    def read(self, image: bytes) -> str: ...


class LanguageDetector(Protocol):
    """Guesses a message's language (ISO code such as "hi", "pa", "en"), or None when unsure."""

    def detect(self, text: str) -> str | None: ...


@dataclass(frozen=True)
class PersonalData:
    """A piece of personal data found in a text: what kind, and where (character offsets)."""

    kind: str  # card, card_cvv, bank_account, pin, password, aadhaar, pan, email, phone, other
    start: int
    end: int


class PersonalDataFinder(Protocol):
    def find(self, text: str) -> list[PersonalData]: ...


class Translator(Protocol):
    """Translates our own English evidence reasons into the reader's language."""

    def translate(self, text: str, target_language: str) -> str: ...


@dataclass(frozen=True)
class FamousFace:
    name: str
    confidence: float  # 0-100


class FaceRecognizer(Protocol):
    """Recognises famous people in a picture (used only to spot fake celebrity endorsements)."""

    def famous_faces(self, image: bytes) -> list[FamousFace]: ...


class MalwareScanStatus(Protocol):
    """The result a malware scanner left on an uploaded file, or None while it has not finished."""

    def status(self, blob_key: str) -> str | None: ...


class ImageEmbedder(Protocol):
    def embed(self, image: bytes) -> list[float]: ...


class DeepfakeDetector(Protocol):
    version: str

    def score(self, frames: Sequence[bytes], audio: bytes | None) -> dict[str, float]:
        """Scores per modality, e.g. {"picture": 0.7, "voice": 0.4, "lips": 0.6}. 1.0 = looks fake."""
        ...


@dataclass(frozen=True)
class SandboxTask:
    kind: str  # "link" | "tool"
    job_id: str
    inputs: Mapping[str, Any]
    timeout_seconds: int


class SandboxRunner(Protocol):
    """Runs a suspicious item in a throwaway computer and returns its raw observation report."""

    def run(self, task: SandboxTask) -> dict[str, Any]: ...


class SpeechStream(Protocol):
    """One live transcription. Audio goes in; finished sentences come out. Nothing is stored."""

    async def send_audio(self, pcm16: bytes) -> None: ...
    async def finish(self) -> None: ...
    def sentences(self) -> AsyncIterator[str]: ...


class SpeechToText(Protocol):
    async def open(self, sample_rate: int, language: str) -> SpeechStream: ...


class CallLine(Protocol):
    """A phone provider's way of answering our number (Twilio first; Exotel could follow)."""

    content_type: str

    def ask_for_code(self, action_url: str) -> str: ...
    def protect(self, stream_url: str, session_id: str, stream_token: str, max_seconds: int) -> str: ...
    def refuse(self) -> str: ...


class Workflow(Protocol):
    """Starts the manager for a job: a local thread pool, or Step Functions on AWS."""

    def start(self, job_id: str, item: Item, check_names: Sequence[str]) -> None: ...
