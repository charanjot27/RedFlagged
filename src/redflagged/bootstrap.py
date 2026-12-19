"""Composition root: the only place that knows which adapter implements which port.

Check modules are imported lazily, so a missing optional dependency (Playwright, OpenCV, ...)
disables one check (which then reports "Not sure") instead of breaking the whole bot.
"""

from __future__ import annotations

import importlib
import logging
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.adapters.local_workflow import LocalWorkflow
from redflagged.adapters.memory_store import InMemoryStore
from redflagged.application.check_item import CheckItemService
from redflagged.application.checks.base import Check
from redflagged.application.conversation import Conversation
from redflagged.application.manager import Manager
from redflagged.application.ports import (
    BlobStore,
    ClaimExtractor,
    DeepfakeDetector,
    DomainAge,
    Explainer,
    FactCheckSearch,
    Messenger,
    SandboxRunner,
    Speaker,
    Store,
    TextModel,
    Workflow,
)
from redflagged.application.reply import ReplyService
from redflagged.config import Settings
from redflagged.domain.items import CheckName

log = logging.getLogger(__name__)


@dataclass
class App:
    settings: Settings
    store: Store
    blobs: BlobStore
    service: CheckItemService
    manager: Manager
    checks: dict[CheckName, Check]
    text_model: TextModel
    fingerprint_key: bytes
    messenger: Messenger | None
    conversation: Conversation | None
    call_guard: Any
    workflow: Workflow
    extras: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class Dependencies:
    """Everything the checks need. Optional services may be None."""

    blobs: BlobStore
    runner: SandboxRunner | None
    text_model: TextModel
    fact_search: FactCheckSearch | None = None
    claims: ClaimExtractor | None = None
    domain_age: DomainAge | None = None
    detector: DeepfakeDetector | None = None
    deepfake_trusted: bool = False
    photo_index_key: str = "photo-index/index.json"


def _optional(builder: Callable[[], Any], what: str) -> Any:
    try:
        return builder()
    except ImportError as exc:
        log.warning("%s disabled: %s", what, exc)
        return None


def _cls(module: str, name: str) -> Any:
    return getattr(importlib.import_module(module), name)


def build_checks(deps: Dependencies) -> dict[CheckName, Check]:
    """Every check, wired to its ports. A check that cannot be built is left out (=> Not sure)."""
    checks: dict[CheckName, Check] = {}

    def add(name: CheckName, builder: Callable[[], Check]) -> None:
        check = _optional(builder, f"check {name.value}")
        if check is not None:
            checks[name] = check

    genuine = _optional(
        lambda: _cls("redflagged.domain.sites", "GenuineSites").default(), "genuine site list"
    )
    photo_index = _optional(
        lambda: _cls("redflagged.adapters.photo_index", "JsonPhotoIndex")(
            deps.blobs, index_key=deps.photo_index_key
        ),
        "photo index",
    )

    add(
        CheckName.MESSAGE,
        lambda: _cls("redflagged.application.checks.message", "MessageCheck")(deps.text_model),
    )
    add(
        CheckName.NEWS,
        lambda: _cls("redflagged.application.checks.news", "NewsCheck")(
            deps.fact_search, claims=deps.claims, domain_age=deps.domain_age, tone_model=deps.text_model
        ),
    )
    if genuine is not None:
        add(
            CheckName.LINK_DOMAIN,
            lambda: _cls("redflagged.application.checks.link_domain", "LinkDomainCheck")(
                genuine, domain_age=deps.domain_age
            ),
        )
        if deps.runner is not None:
            add(
                CheckName.LINK,
                lambda: _cls("redflagged.application.checks.link", "LinkCheck")(deps.runner, genuine),
            )
    reader = _optional(lambda: _cls("redflagged.adapters.apk_reader", "ApkReader")(), "app file reader")
    if reader is not None:
        add(
            CheckName.APP_PERMISSIONS,
            lambda: _cls("redflagged.application.checks.app", "AppPermissionsCheck")(deps.blobs, reader),
        )
        add(
            CheckName.APP_DISGUISE,
            lambda: _cls("redflagged.application.checks.app", "AppDisguiseCheck")(deps.blobs, reader),
        )
    if photo_index is not None:
        add(
            CheckName.CHEAPFAKE,
            lambda: _cls("redflagged.application.checks.photo", "CheapfakeCheck")(deps.blobs, photo_index),
        )
        add(
            CheckName.MORPH,
            lambda: _cls("redflagged.application.checks.photo", "MorphCheck")(deps.blobs, photo_index),
        )
    add(
        CheckName.DEEPFAKE,
        lambda: _cls("redflagged.application.checks.deepfake", "DeepfakeCheck")(
            deps.blobs, deps.detector, trusted=deps.deepfake_trusted
        ),
    )
    add(CheckName.TOOL_TEXT, lambda: _cls("redflagged.application.checks.tool", "ToolTextCheck")(deps.blobs))
    if deps.runner is not None:
        add(
            CheckName.TOOL,
            lambda: _cls("redflagged.application.checks.tool", "ToolCheck")(deps.runner, deps.blobs),
        )
    return checks


def model_version(text_model: TextModel, detector: DeepfakeDetector | None) -> str:
    deepfake = detector.version if detector is not None else "none"
    return f"text={text_model.version};deepfake={deepfake}"


def _call_guard(text_model: TextModel) -> Any:
    return _optional(
        lambda: _cls("redflagged.application.call_guard", "CallGuard")(model=text_model), "call guard"
    )


def _heuristic_model() -> TextModel:
    model: TextModel = _cls("redflagged.adapters.heuristic_text_model", "HeuristicTextModel")()
    return model


# --- local ----------------------------------------------------------------------------------


def local_fingerprint_key(settings: Settings) -> bytes:
    """Use FINGERPRINT_KEY if given, else a random key kept in the local data folder (mode 600)."""
    if settings.fingerprint_key:
        return settings.fingerprint_key.encode()
    path = settings.data_dir / "fingerprint.key"
    if path.exists():
        return path.read_bytes().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32).encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
    return key


def _screenshot_reader() -> Any:
    """Tesseract OCR when installed, so screenshots of messages and links get checked."""
    from redflagged.adapters.tesseract import tesseract_reader

    return tesseract_reader()


def build_local(
    settings: Settings,
    messenger: Messenger | None = None,
    store: Store | None = None,
    background: bool = True,
    runner: SandboxRunner | None = None,
    use_sandbox: bool = True,
) -> App:
    data_dir = Path(settings.local_data_dir)
    if store is None:
        if settings.local_store == "memory":
            store = InMemoryStore()
        else:
            from redflagged.adapters.sqlite_store import SqliteStore

            store = SqliteStore(data_dir / "memory.sqlite3")
    blobs: BlobStore = LocalBlobStore(data_dir / "blobs")
    if runner is None and use_sandbox:
        runner = _optional(
            lambda: _cls("redflagged.adapters.sandbox_local", "LocalSandboxRunner")(
                blobs, use_docker=settings.sandbox_use_docker
            ),
            "local sandbox",
        )

    text_model = _heuristic_model()
    fact_search = None
    if settings.factcheck_api_key:
        fact_search = _optional(
            lambda: _cls("redflagged.adapters.google_factcheck", "GoogleFactCheckSearch")(
                settings.factcheck_api_key
            ),
            "fact-check search",
        )
    domain_age = _optional(lambda: _cls("redflagged.adapters.rdap", "RdapDomainAge")(), "domain age")

    explainer: Explainer | None = None
    speaker: Speaker | None = None
    claims: ClaimExtractor | None = None
    if settings.bedrock_model_id or settings.polly_enabled:
        import boto3

        if settings.bedrock_model_id:
            from redflagged.adapters.bedrock import BedrockClaimExtractor, BedrockExplainer

            bedrock = boto3.client("bedrock-runtime", region_name=settings.region)
            explainer = BedrockExplainer(bedrock, settings.bedrock_model_id)
            claims = BedrockClaimExtractor(bedrock, settings.bedrock_model_id)
        if settings.polly_enabled:
            from redflagged.adapters.polly import PollySpeaker

            speaker = PollySpeaker(boto3.client("polly", region_name=settings.region))

    deps = Dependencies(
        blobs=blobs,
        runner=runner,
        text_model=text_model,
        fact_search=fact_search,
        claims=claims,
        domain_age=domain_age,
    )
    checks = build_checks(deps)
    manager = Manager(checks)
    key = local_fingerprint_key(settings)

    bot = None
    if messenger is None and settings.telegram_bot_token:
        from redflagged.adapters.telegram import TelegramBot

        bot = TelegramBot(settings.telegram_bot_token, max_file_bytes=settings.max_file_mb * 1_048_576)
        messenger = bot

    workflow = LocalWorkflow(manager, background=background)
    service = CheckItemService(
        store=store,
        workflow=workflow,
        reply=ReplyService(explainer=explainer, speaker=speaker),
        messenger=messenger,
        blobs=blobs,
        model_version=model_version(text_model, None),
        screenshot_reader=_screenshot_reader(),
    )
    workflow.on_done = service.finish

    conversation = None
    if messenger is not None:
        files = bot if bot is not None else _NoFiles()
        conversation = Conversation(
            service=service,
            store=store,
            messenger=messenger,
            blobs=blobs,
            files=files,
            fingerprint_key=key,
            max_file_bytes=settings.max_file_mb * 1_048_576,
            checks_per_hour=settings.checks_per_hour,
            daily_budget=settings.daily_budget_checks,
        )
    return App(
        settings=settings,
        store=store,
        blobs=blobs,
        service=service,
        manager=manager,
        checks=checks,
        text_model=text_model,
        fingerprint_key=key,
        messenger=messenger,
        conversation=conversation,
        call_guard=_call_guard(text_model),
        workflow=workflow,
        extras={"bot": bot},
    )


class _NoFiles:
    def get_file(self, file_id: str) -> tuple[bytes, str]:
        raise FileNotFoundError("no file source configured")


# --- AWS ------------------------------------------------------------------------------------


def build_aws(settings: Settings) -> App:
    import boto3
    from botocore.config import Config

    from redflagged.adapters.dynamodb import DynamoStore
    from redflagged.adapters.routed_blobs import RoutedBlobStore
    from redflagged.adapters.s3 import S3BlobStore
    from redflagged.adapters.secrets import SecretCache
    from redflagged.adapters.stepfunctions import StepFunctionsWorkflow
    from redflagged.adapters.telegram import TelegramBot

    cfg = Config(region_name=settings.region, retries={"mode": "standard", "max_attempts": 3})
    client: Callable[[str], Any] = lambda name: boto3.client(name, config=cfg)  # noqa: E731

    secret_cache = SecretCache(client("secretsmanager"))
    telegram_secret = secret_cache.get(settings.telegram_secret_arn) if settings.telegram_secret_arn else {}
    bot_token = telegram_secret.get("bot_token", "")
    key = telegram_secret.get("fingerprint_key", "").encode()
    if len(key) < 16:
        raise RuntimeError("the Telegram secret must contain a fingerprint_key of at least 16 characters")

    store = DynamoStore(boto3.resource("dynamodb", config=cfg).Table(settings.table_name))
    s3 = client("s3")
    kms = settings.kms_key_id or None
    incoming = S3BlobStore(s3, settings.blob_bucket, kms)
    evidence = S3BlobStore(s3, settings.evidence_bucket or settings.blob_bucket, kms)
    photo = S3BlobStore(s3, settings.photo_index_bucket or settings.blob_bucket, kms)
    blobs = RoutedBlobStore(
        {"evidence/": evidence, "sandbox-": evidence, "photo-index/": photo}, default=incoming
    )

    if settings.text_endpoint:
        from redflagged.adapters.sagemaker import SageMakerTextModel

        text_model: TextModel = SageMakerTextModel(
            client("sagemaker-runtime"), settings.text_endpoint, settings.text_model_version
        )
    else:
        text_model = _heuristic_model()
    detector: DeepfakeDetector | None = None
    if settings.deepfake_endpoint:
        from redflagged.adapters.sagemaker import SageMakerDeepfakeDetector

        detector = SageMakerDeepfakeDetector(
            client("sagemaker-runtime"), settings.deepfake_endpoint, settings.deepfake_model_version
        )

    explainer: Explainer | None = None
    claims: ClaimExtractor | None = None
    if settings.bedrock_model_id:
        from redflagged.adapters.bedrock import BedrockClaimExtractor, BedrockExplainer

        bedrock = client("bedrock-runtime")
        explainer = BedrockExplainer(bedrock, settings.bedrock_model_id)
        claims = BedrockClaimExtractor(bedrock, settings.bedrock_model_id)
    speaker: Speaker | None = None
    if settings.polly_enabled:
        from redflagged.adapters.polly import PollySpeaker

        speaker = PollySpeaker(client("polly"))

    factcheck_key = settings.factcheck_api_key
    if not factcheck_key and settings.factcheck_secret_arn:
        factcheck_key = secret_cache.get(settings.factcheck_secret_arn).get("api_key", "")
    fact_search = None
    if factcheck_key:
        fact_search = _optional(
            lambda: _cls("redflagged.adapters.google_factcheck", "GoogleFactCheckSearch")(factcheck_key),
            "fact-check search",
        )

    runner = None
    if settings.sandbox_cluster:
        runner = _optional(
            lambda: _cls("redflagged.adapters.sandbox_fargate", "FargateSandboxRunner")(
                client("ecs"),
                blobs,
                settings.sandbox_cluster,
                settings.sandbox_task_definition,
                list(settings.sandbox_subnets),
                list(settings.sandbox_security_groups),
            ),
            "fargate sandbox",
        )
    deps = Dependencies(
        blobs=blobs,
        runner=runner,
        text_model=text_model,
        fact_search=fact_search,
        claims=claims,
        domain_age=_optional(lambda: _cls("redflagged.adapters.rdap", "RdapDomainAge")(), "domain age"),
        detector=detector,
        deepfake_trusted=settings.deepfake_trusted,
    )
    checks = build_checks(deps)
    manager = Manager(checks)

    bot = TelegramBot(bot_token, max_file_bytes=settings.max_file_mb * 1_048_576) if bot_token else None
    workflow = StepFunctionsWorkflow(client("stepfunctions"), settings.state_machine_arn)
    service = CheckItemService(
        store=store,
        workflow=workflow,
        reply=ReplyService(explainer=explainer, speaker=speaker),
        messenger=bot,
        blobs=blobs,
        model_version=model_version(text_model, detector),
        # Lambda has no Tesseract unless a layer adds it; without it screenshots are checked as photos.
        screenshot_reader=_screenshot_reader(),
    )
    conversation = None
    if bot is not None:
        conversation = Conversation(
            service=service,
            store=store,
            messenger=bot,
            blobs=blobs,
            files=bot,
            fingerprint_key=key,
            max_file_bytes=settings.max_file_mb * 1_048_576,
            checks_per_hour=settings.checks_per_hour,
            daily_budget=settings.daily_budget_checks,
        )
    return App(
        settings=settings,
        store=store,
        blobs=blobs,
        service=service,
        manager=manager,
        checks=checks,
        text_model=text_model,
        fingerprint_key=key,
        messenger=bot,
        conversation=conversation,
        call_guard=_call_guard(text_model),
        workflow=workflow,
        extras={"telegram_secret": telegram_secret, "secret_cache": secret_cache, "runner": runner},
    )


_APP: App | None = None


def app_from_env() -> App:
    """One App per warm Lambda container (or per local process)."""
    global _APP
    if _APP is None:
        settings = Settings.from_env()
        _APP = build_aws(settings) if settings.mode == "aws" else build_local(settings)
    return _APP


def reset_app() -> None:
    global _APP
    _APP = None


def call_protection(app: App) -> Any:
    """'Add Red Flagged to the call' for this app's store and call guard (docs/calls.md)."""
    import hashlib
    import hmac

    from redflagged.application.call_protection import CallProtection

    secret = hmac.new(app.fingerprint_key, b"call-protection", hashlib.sha256).digest()
    return CallProtection(
        store=app.store, guard=app.call_guard, join_number=app.settings.join_number, secret=secret
    )
