"""`redflagged` command line: run checks locally, the local bot, the local server, and admin tasks."""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import sys
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from redflagged.adapters.console_messenger import RecordingMessenger
from redflagged.application.check_item import ChatRef
from redflagged.application.reply import Outcome
from redflagged.bootstrap import App, build_local
from redflagged.config import Settings
from redflagged.domain.fingerprint import file_fingerprint, link_fingerprint, text_fingerprint
from redflagged.domain.items import Item, ItemKind, extract_urls

log = logging.getLogger("redflagged")

_EXTENSION_KINDS = {
    ".apk": ItemKind.APP,
    ".xapk": ItemKind.APP,
    ".jpg": ItemKind.PHOTO,
    ".jpeg": ItemKind.PHOTO,
    ".png": ItemKind.PHOTO,
    ".webp": ItemKind.PHOTO,
    ".mp4": ItemKind.VIDEO,
    ".mov": ItemKind.VIDEO,
    ".webm": ItemKind.VIDEO,
}


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.from_env()
    if getattr(args, "data_dir", None):
        settings = replace(settings, local_data_dir=args.data_dir)
    return settings


def _kind_for(path: Path, given: str | None) -> ItemKind:
    if given:
        return ItemKind(given)
    return _EXTENSION_KINDS.get(path.suffix.lower(), ItemKind.TOOL)


def cmd_check(args: argparse.Namespace) -> int:
    app = build_local(_settings(args), messenger=RecordingMessenger(), background=False)
    key = app.fingerprint_key
    if args.what == "text":
        urls = extract_urls(args.value)
        item = Item(
            kind=ItemKind.TEXT, text=args.value, url=urls[0] if urls else None, language=args.language
        )
        fingerprint = text_fingerprint(key, args.value)
    elif args.what == "link":
        item = Item(kind=ItemKind.LINK, url=args.value, language=args.language)
        fingerprint = link_fingerprint(key, args.value)
    else:
        path = Path(args.value)
        data = path.read_bytes()
        blob_key = f"incoming/{uuid.uuid4().hex}{path.suffix.lower()}"
        app.blobs.put(blob_key, data)
        item = Item(
            kind=_kind_for(path, args.kind),
            blob_key=blob_key,
            filename=path.name,
            mime=mimetypes.guess_type(path.name)[0],
            size_bytes=len(data),
            caption=args.caption,
            declared_purpose=args.purpose,
            language=args.language,
        )
        fingerprint = file_fingerprint(data)

    if args.fresh:
        fingerprint = f"{fingerprint}:{uuid.uuid4().hex}"
    submission = app.service.submit(item, fingerprint, ChatRef("cli", "local", args.language))
    outcome = submission.outcome
    if outcome is None:
        result = app.service.result(submission.job_id) or {}
        if not result.get("outcome"):
            print("The check did not finish.", file=sys.stderr)
            return 2
        outcome = Outcome.from_dict(result["outcome"])
    _print_outcome(app, outcome, args.json, cached=submission.cached)
    return 0


def _print_outcome(app: App, outcome: Outcome, as_json: bool, cached: bool) -> None:
    reply = app.service.reply.compose(outcome, "en")
    if as_json:
        print(
            json.dumps(
                {
                    "cached": cached,
                    "outcome": outcome.to_dict(),
                    "evidence": app.store.evidence(outcome.job_id),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    print(reply.text)
    if outcome.video_key:
        print(f"\nEvidence video: {app.blobs.presign_get(outcome.video_key)}")
    if cached:
        print("\n(answered from memory)")


def cmd_bot(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if not settings.telegram_bot_token:
        print("Set TELEGRAM_BOT_TOKEN first (from @BotFather).", file=sys.stderr)
        return 2
    app = build_local(settings)
    bot = app.extras["bot"]
    assert app.conversation is not None
    bot.delete_webhook()  # long polling and a webhook cannot be used together
    print("Red Flagged bot is running. Press Ctrl+C to stop.")
    offset: int | None = None
    while True:
        try:
            updates = bot.get_updates(offset, timeout=25)
        except KeyboardInterrupt:
            return 0
        except Exception:
            log.exception("polling failed; retrying in 5 seconds")
            time.sleep(5)
            continue
        for update in updates:
            offset = int(update["update_id"]) + 1
            try:
                app.conversation.handle_update(update)
            except Exception:
                log.exception("update %s failed", update.get("update_id"))


def cmd_serve(args: argparse.Namespace) -> int:
    from redflagged.entrypoints.local_server import serve

    serve(build_local(_settings(args)), host=args.host, port=args.port)
    return 0


def cmd_set_webhook(args: argparse.Namespace) -> int:
    from redflagged.adapters.telegram import TelegramBot

    settings = _settings(args)
    if not settings.telegram_bot_token or not settings.telegram_webhook_secret:
        print("Set TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET first.", file=sys.stderr)
        return 2
    if not args.url.startswith("https://"):
        print("Telegram webhooks must use https://", file=sys.stderr)
        return 2
    TelegramBot(settings.telegram_bot_token).set_webhook(args.url, settings.telegram_webhook_secret)
    print("Webhook set.")
    return 0


def _admin_store(settings: Settings) -> Any:
    if settings.mode == "aws":
        import boto3

        from redflagged.adapters.dynamodb import DynamoStore

        return DynamoStore(boto3.resource("dynamodb", region_name=settings.region).Table(settings.table_name))
    return build_local(settings, use_sandbox=False).store


def cmd_add_api_key(args: argparse.Namespace) -> int:
    from redflagged.entrypoints.api import hash_api_key, new_api_key

    store = _admin_store(_settings(args))
    key = new_api_key()
    store.add_api_key(hash_api_key(key), {"client_id": uuid.uuid4().hex[:12], "name": args.name})
    print(f"API key for {args.name} (shown only once, store it safely):\n{key}")
    return 0


def cmd_index_photo(args: argparse.Namespace) -> int:
    from redflagged.adapters.photo_index import JsonPhotoIndex

    app = build_local(_settings(args), use_sandbox=False)
    photo = JsonPhotoIndex(app.blobs).add(
        Path(args.file).read_bytes(),
        date=args.date,
        place=args.place,
        source_url=args.source,
        caption=args.caption or "",
        rating=args.rating or "",
    )
    print(json.dumps({"photo_id": photo.photo_id, "phash": photo.phash}))
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="redflagged", description="Red Flagged: we open it before you do.")
    p.add_argument("--data-dir", help="local data folder (default .redflagged)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="check one item locally and print the verdict")
    c.add_argument("what", choices=["text", "link", "file"])
    c.add_argument("value", help="the text, the link, or the file path")
    c.add_argument("--kind", choices=[k.value for k in ItemKind if k not in (ItemKind.TEXT, ItemKind.LINK)])
    c.add_argument("--caption")
    c.add_argument("--purpose", help="for tools: what the tool is for (e.g. 'deploys to AWS')")
    c.add_argument("--language", default="en", choices=["en", "hi", "pa", "hinglish"])
    c.add_argument("--json", action="store_true", help="print the full result and evidence as JSON")
    c.add_argument("--fresh", action="store_true", help="ignore remembered results")
    c.set_defaults(fn=cmd_check)

    b = sub.add_parser("bot", help="run the Telegram bot locally (long polling)")
    b.set_defaults(fn=cmd_bot)

    s = sub.add_parser("serve", help="local API server and web pages")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)
    s.set_defaults(fn=cmd_serve)

    w = sub.add_parser("set-webhook", help="point Telegram at the deployed webhook URL")
    w.add_argument("url")
    w.set_defaults(fn=cmd_set_webhook)

    k = sub.add_parser("add-api-key", help="create a paid-API key (printed once)")
    k.add_argument("name")
    k.set_defaults(fn=cmd_add_api_key)

    i = sub.add_parser("index-photo", help="add a fact-checked photo to the local photo collection")
    i.add_argument("file")
    i.add_argument("--date", required=True)
    i.add_argument("--place", required=True)
    i.add_argument("--source", required=True, help="URL of the fact-check")
    i.add_argument("--caption")
    i.add_argument("--rating")
    i.set_defaults(fn=cmd_index_photo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s"
    )
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
