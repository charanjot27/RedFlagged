"""`redflagged` command line: run checks locally, the local bot, the local server, and admin tasks."""

from __future__ import annotations

import argparse
import csv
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


def _build_item(
    app: App,
    what: str,
    value: str,
    *,
    kind: str | None = None,
    caption: str | None = None,
    purpose: str | None = None,
    language: str = "en",
) -> tuple[Item, str]:
    """Turn a command-line input into an item and its fingerprint (as the bot would)."""
    key = app.fingerprint_key
    if what == "text":
        urls = extract_urls(value)
        item = Item(kind=ItemKind.TEXT, text=value, url=urls[0] if urls else None, language=language)
        return item, text_fingerprint(key, value)
    if what == "link":
        return Item(kind=ItemKind.LINK, url=value, language=language), link_fingerprint(key, value)
    path = Path(value)
    data = path.read_bytes()
    blob_key = f"incoming/{uuid.uuid4().hex}{path.suffix.lower()}"
    app.blobs.put(blob_key, data)
    item = Item(
        kind=_kind_for(path, kind),
        blob_key=blob_key,
        filename=path.name,
        mime=mimetypes.guess_type(path.name)[0],
        size_bytes=len(data),
        caption=caption,
        declared_purpose=purpose,
        language=language,
    )
    return item, file_fingerprint(data)


def _run_once(app: App, item: Item, fingerprint: str, language: str) -> tuple[Outcome | None, bool]:
    submission = app.service.submit(item, fingerprint, ChatRef("cli", "local", language))
    if submission.outcome is not None:
        return submission.outcome, submission.cached
    result = app.service.result(submission.job_id) or {}
    if not result.get("outcome"):
        return None, False
    return Outcome.from_dict(result["outcome"]), False


def cmd_check(args: argparse.Namespace) -> int:
    app = build_local(_settings(args), messenger=RecordingMessenger(), background=False)
    item, fingerprint = _build_item(
        app,
        args.what,
        args.value,
        kind=args.kind,
        caption=args.caption,
        purpose=args.purpose,
        language=args.language,
    )
    if args.fresh:
        fingerprint = f"{fingerprint}:{uuid.uuid4().hex}"
    outcome, cached = _run_once(app, item, fingerprint, args.language)
    if outcome is None:
        print("The check did not finish.", file=sys.stderr)
        return 2
    _print_outcome(app, outcome, args.json, cached=cached, language=args.language)
    return 0


def _print_outcome(app: App, outcome: Outcome, as_json: bool, cached: bool, language: str = "en") -> None:
    reply = app.service.reply.compose(outcome, language, speak=False)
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


def cmd_evaluate(args: argparse.Namespace) -> int:
    """Run a labelled sample set and report misses and false alarms per type and language."""
    from redflagged.application.evaluation import Scored, add_error, render, score

    app = build_local(_settings(args), messenger=RecordingMessenger(), background=False)
    base = Path(args.samples).resolve().parent
    scored: list[Scored] = []
    errored: list[str] = []
    with Path(args.samples).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for n, row in enumerate(rows, start=1):
        what, label = row["what"].strip(), row["label"].strip()
        language = (row.get("language") or "en").strip()
        group = f"{row.get('group') or what}/{language}"
        value = row["value"]
        if what == "file":
            value = str((base / value).resolve())
        try:
            item, fingerprint = _build_item(
                app,
                what,
                value,
                kind=(row.get("kind") or None),
                caption=(row.get("caption") or None),
                purpose=(row.get("purpose") or None),
                language=language,
            )
            outcome, _ = _run_once(app, item, f"{fingerprint}:{uuid.uuid4().hex}", language)
        except (OSError, ValueError) as exc:
            log.warning("sample %d could not be checked: %s", n, exc)
            outcome = None
        if outcome is None:
            errored.append(group)
        else:
            scored.append(Scored(group=group, label=label, verdict=outcome.verdict))
        if args.verbose and outcome is not None:
            print(f"{n:>4} {label:<8} {outcome.verdict.value:<18} {group}", file=sys.stderr)

    report = score(scored)
    for group in errored:
        add_error(report, group)
    if args.json:
        print(json.dumps(report.as_rows(), indent=2))
    else:
        print(render(report))
    problems = report.failures(args.max_miss, args.max_false_alarm)
    for p in problems:
        print(f"FAIL {p}", file=sys.stderr)
    return 1 if problems else 0


def cmd_prepare_data(args: argparse.Namespace) -> int:
    """Remove personal details and exact duplicates from collected messages before labelling."""
    from redflagged.application.redaction import redact
    from redflagged.bootstrap import personal_data_finder
    from redflagged.domain.fingerprint import tidy_text

    finder = personal_data_finder(_settings(args))  # Amazon Comprehend PII when RF_USE_AWS_AI=1

    with Path(args.source).open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "text" not in reader.fieldnames:
            print("The input CSV needs a 'text' column.", file=sys.stderr)
            return 2
        fieldnames = list(reader.fieldnames)
        seen: set[str] = set()
        kept: list[dict[str, str]] = []
        dropped = 0
        for row in reader:
            row["text"] = redact(row.get("text") or "", finder)
            key = tidy_text(row["text"])
            if not key or key in seen:
                dropped += 1
                continue
            seen.add(key)
            kept.append(row)
    with Path(args.out).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(kept)
    print(f"Wrote {len(kept)} rows to {args.out} ({dropped} empty or duplicate rows dropped).")
    print("A person must still read every row for names before it is labelled or used.")
    return 0


def cmd_index_photos(args: argparse.Namespace) -> int:
    """Add many fact-checked photos from a CSV: file,date,place,source,caption,rating."""
    from redflagged.adapters.photo_index import JsonPhotoIndex

    app = build_local(_settings(args), use_sandbox=False)
    index = JsonPhotoIndex(app.blobs)
    manifest = Path(args.manifest).resolve()
    added = failed = 0
    with manifest.open(encoding="utf-8", newline="") as f:
        entries = list(csv.DictReader(f))
    for n, row in enumerate(entries, start=2):
        missing = [c for c in ("file", "date", "place", "source") if not (row.get(c) or "").strip()]
        if missing:
            print(f"line {n}: missing {', '.join(missing)}", file=sys.stderr)
            failed += 1
            continue
        try:
            index.add(
                (manifest.parent / row["file"]).read_bytes(),
                date=row["date"],
                place=row["place"],
                source_url=row["source"],
                caption=row.get("caption") or "",
                rating=row.get("rating") or "",
            )
            added += 1
        except (OSError, ValueError) as exc:
            print(f"line {n}: {exc}", file=sys.stderr)
            failed += 1
    print(f"Added {added} photos ({failed} failed).")
    return 1 if failed else 0


def cmd_telephony(args: argparse.Namespace) -> int:
    """The Red Flagged phone line for 'Add Red Flagged to the call' (docs/calls.md)."""
    try:
        from redflagged.entrypoints.telephony_server import serve
    except ImportError:
        print('Install the phone-line extras first: pip install -e ".[telephony]"', file=sys.stderr)
        return 2
    serve(host=args.host, port=args.port)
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

    ip = sub.add_parser("index-photos", help="add many fact-checked photos from a CSV manifest")
    ip.add_argument("manifest", help="CSV with columns file,date,place,source[,caption,rating]")
    ip.set_defaults(fn=cmd_index_photos)

    e = sub.add_parser("evaluate", help="run a labelled sample set: misses and false alarms per group")
    e.add_argument("samples", help="CSV with columns what,value,label[,language,group,kind,caption,purpose]")
    e.add_argument(
        "--max-miss", type=float, default=0.05, help="allowed share of bad items answered 'Nothing bad found'"
    )
    e.add_argument(
        "--max-false-alarm", type=float, default=0.02, help="allowed share of genuine items answered Danger"
    )
    e.add_argument("--json", action="store_true")
    e.set_defaults(fn=cmd_evaluate)

    t = sub.add_parser("telephony", help="phone line for 'Add Red Flagged to the call' (docs/calls.md)")
    t.add_argument("--host", default="127.0.0.1")
    t.add_argument("--port", type=int, default=8093)
    t.set_defaults(fn=cmd_telephony)

    d = sub.add_parser("prepare-data", help="remove personal details and duplicates from collected messages")
    d.add_argument("source", help="CSV with a 'text' column")
    d.add_argument("out")
    d.set_defaults(fn=cmd_prepare_data)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s"
    )
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
