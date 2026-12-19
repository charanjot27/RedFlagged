"""Settings from the environment. Secrets are masked in ``repr`` so they never reach logs."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

_SECRET_FIELDS = frozenset(
    {
        "telegram_bot_token",
        "telegram_webhook_secret",
        "fingerprint_key",
        "factcheck_api_key",
        "twilio_auth_token",
    }
)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    return int(raw) if raw else default


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _env_list(name: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in _env(name).split(",") if p.strip())


@dataclass(frozen=True)
class Settings:
    mode: str = "local"  # local | aws
    region: str = "ap-south-1"

    # memory and files
    table_name: str = ""
    blob_bucket: str = ""
    evidence_bucket: str = ""
    photo_index_bucket: str = ""
    kms_key_id: str = ""
    local_data_dir: str = ".redflagged"
    local_store: str = "sqlite"  # sqlite | memory

    # queue and manager
    queue_url: str = ""
    state_machine_arn: str = ""

    # secrets: either a Secrets Manager ARN (aws) or plain values (local)
    telegram_secret_arn: str = ""
    factcheck_secret_arn: str = ""
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""
    fingerprint_key: str = ""
    factcheck_api_key: str = ""

    # Amazon AI services (docs/aws-ai.md). On AWS they are on unless switched off; on your own
    # computer they are used only with RF_USE_AWS_AI=1 (and AWS credentials).
    use_aws_ai: bool = False
    textract_enabled: bool = True
    comprehend_enabled: bool = True
    translate_enabled: bool = True
    rekognition_enabled: bool = True
    malware_scan_enabled: bool = False  # needs GuardDuty Malware Protection on the incoming bucket
    malware_scan_wait_seconds: int = 60
    bedrock_guardrail_id: str = ""
    bedrock_guardrail_version: str = "DRAFT"

    # models
    bedrock_model_id: str = ""
    polly_enabled: bool = False
    text_endpoint: str = ""
    text_model_version: str = "muril-1"
    deepfake_endpoint: str = ""
    deepfake_model_version: str = "deepfake-1"
    deepfake_trusted: bool = False

    # sandbox (Fargate)
    sandbox_cluster: str = ""
    sandbox_task_definition: str = ""
    sandbox_subnets: tuple[str, ...] = ()
    sandbox_security_groups: tuple[str, ...] = ()
    sandbox_use_docker: bool = False

    # "Add Red Flagged to the call" (docs/calls.md)
    join_number: str = ""  # the Red Flagged phone number users add to a call, e.g. +918000000000
    telephony_public_url: str = ""  # https base Twilio calls for webhooks, e.g. https://calls.example.com
    telephony_public_wss: str = (
        ""  # wss URL Twilio streams audio to, e.g. wss://calls.example.com/telephony/stream
    )
    twilio_auth_token: str = ""
    twilio_secret_arn: str = ""  # Secrets Manager JSON {"auth_token": "..."}
    call_languages: tuple[str, ...] = ("hi-IN", "en-IN")  # hi-IN also follows Hinglish

    # limits
    max_file_mb: int = 20  # Telegram bots can download files up to 20 MB with getFile
    checks_per_hour: int = 20
    daily_budget_checks: int = 5000
    api_checks_per_minute: int = 60
    call_session_secret: str = field(default="", repr=False)

    def __repr__(self) -> str:
        parts = []
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name in _SECRET_FIELDS or f.name == "call_session_secret":
                value = "***" if value else ""
            parts.append(f"{f.name}={value!r}")
        return f"Settings({', '.join(parts)})"

    __str__ = __repr__

    @property
    def data_dir(self) -> Path:
        return Path(self.local_data_dir)

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            mode=_env("REDFLAGGED_MODE", "local"),
            region=_env("AWS_REGION", _env("AWS_DEFAULT_REGION", "ap-south-1")),
            table_name=_env("TABLE_NAME"),
            blob_bucket=_env("BLOB_BUCKET"),
            evidence_bucket=_env("EVIDENCE_BUCKET"),
            photo_index_bucket=_env("PHOTO_INDEX_BUCKET"),
            kms_key_id=_env("KMS_KEY_ID"),
            local_data_dir=_env("LOCAL_DATA_DIR", ".redflagged"),
            local_store=_env("LOCAL_STORE", "sqlite"),
            queue_url=_env("QUEUE_URL"),
            state_machine_arn=_env("STATE_MACHINE_ARN"),
            telegram_secret_arn=_env("TELEGRAM_SECRET_ARN"),
            factcheck_secret_arn=_env("FACTCHECK_SECRET_ARN"),
            telegram_bot_token=_env("TELEGRAM_BOT_TOKEN"),
            telegram_webhook_secret=_env("TELEGRAM_WEBHOOK_SECRET"),
            fingerprint_key=_env("FINGERPRINT_KEY"),
            factcheck_api_key=_env("FACTCHECK_API_KEY"),
            use_aws_ai=_env_bool("RF_USE_AWS_AI", False),
            textract_enabled=_env_bool("TEXTRACT_ENABLED", True),
            comprehend_enabled=_env_bool("COMPREHEND_ENABLED", True),
            translate_enabled=_env_bool("TRANSLATE_ENABLED", True),
            rekognition_enabled=_env_bool("REKOGNITION_ENABLED", True),
            malware_scan_enabled=_env_bool("MALWARE_SCAN_ENABLED", False),
            malware_scan_wait_seconds=_env_int("MALWARE_SCAN_WAIT_SECONDS", 60),
            bedrock_guardrail_id=_env("BEDROCK_GUARDRAIL_ID"),
            bedrock_guardrail_version=_env("BEDROCK_GUARDRAIL_VERSION", "DRAFT"),
            bedrock_model_id=_env("BEDROCK_MODEL_ID"),
            polly_enabled=_env_bool("POLLY_ENABLED", False),
            text_endpoint=_env("TEXT_ENDPOINT"),
            text_model_version=_env("TEXT_MODEL_VERSION", "muril-1"),
            deepfake_endpoint=_env("DEEPFAKE_ENDPOINT"),
            deepfake_model_version=_env("DEEPFAKE_MODEL_VERSION", "deepfake-1"),
            deepfake_trusted=_env_bool("DEEPFAKE_TRUSTED", False),
            sandbox_cluster=_env("SANDBOX_CLUSTER"),
            sandbox_task_definition=_env("SANDBOX_TASK_DEFINITION"),
            sandbox_subnets=_env_list("SANDBOX_SUBNETS"),
            sandbox_security_groups=_env_list("SANDBOX_SECURITY_GROUPS"),
            sandbox_use_docker=_env_bool("SANDBOX_USE_DOCKER", False),
            max_file_mb=_env_int("MAX_FILE_MB", 20),
            checks_per_hour=_env_int("CHECKS_PER_HOUR", 20),
            daily_budget_checks=_env_int("DAILY_BUDGET_CHECKS", 5000),
            api_checks_per_minute=_env_int("API_CHECKS_PER_MINUTE", 60),
            call_session_secret=_env("CALL_SESSION_SECRET"),
            join_number=_env("RF_JOIN_NUMBER"),
            telephony_public_url=_env("TELEPHONY_PUBLIC_URL").rstrip("/"),
            telephony_public_wss=_env("TELEPHONY_PUBLIC_WSS"),
            twilio_auth_token=_env("TWILIO_AUTH_TOKEN"),
            twilio_secret_arn=_env("TWILIO_SECRET_ARN"),
            call_languages=_env_list("CALL_LANGUAGES") or ("hi-IN", "en-IN"),
        )
