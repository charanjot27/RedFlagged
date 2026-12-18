"""One forward travels from a Telegram update to a reply, through the real local wiring."""

import threading
from dataclasses import replace

from redflagged.adapters.console_messenger import RecordingMessenger
from redflagged.adapters.memory_store import InMemoryStore
from redflagged.application.check_item import ChatRef
from redflagged.bootstrap import build_local
from redflagged.config import Settings
from redflagged.domain.evidence import CheckResult
from redflagged.domain.fingerprint import text_fingerprint
from redflagged.domain.items import CheckName, Item, ItemKind
from redflagged.domain.verdict import Verdict
from tests.helpers import make_app, update

SCAM = "URGENT: your SBI account is blocked. Send the OTP you received to this number to unlock it now"


def test_text_scam_gets_a_reply_with_headline(tmp_path):
    app = make_app(tmp_path)
    app.conversation.handle_update(update(1, "/agree"))
    app.conversation.handle_update(update(2, SCAM))
    reply = app.messenger.texts_for("7")[-1]
    assert reply.startswith(("🚩", "⚠️"))
    assert "safe" not in reply.lower()


def test_repeat_is_answered_from_memory_without_rerunning(tmp_path):
    app = make_app(tmp_path)
    runs = []
    original = app.manager.run
    app.manager.run = lambda item, names: runs.append(names) or original(item, names)
    item = Item(kind=ItemKind.TEXT, text=SCAM)
    fp = text_fingerprint(app.fingerprint_key, SCAM)
    first = app.service.submit(item, fp, ChatRef("telegram", "1"))
    second = app.service.submit(item, fp, ChatRef("telegram", "2"))
    outcome = app.service.result(first.job_id)["outcome"]
    if outcome["verdict"] == Verdict.NOT_SURE.value:
        assert len(runs) == 2  # Not sure is never remembered
    else:
        assert second.cached and len(runs) == 1


def test_two_people_same_new_item_run_once_and_both_get_answer(tmp_path):
    started = threading.Event()
    release = threading.Event()
    calls = []

    class SlowCheck:
        name = CheckName.MESSAGE

        def run(self, item):
            calls.append(1)
            started.set()
            release.wait(5)
            return CheckResult("message", True)

    messenger = RecordingMessenger()
    settings = Settings(local_data_dir=str(tmp_path), local_store="memory", fingerprint_key="f" * 32)
    app = build_local(
        settings, messenger=messenger, store=InMemoryStore(), background=True, use_sandbox=False
    )
    app.manager.checks = {CheckName.MESSAGE: SlowCheck()}
    item = Item(kind=ItemKind.TEXT, text="hello friend, how are you")
    fp = text_fingerprint(app.fingerprint_key, item.text)
    a = app.service.submit(item, fp, ChatRef("telegram", "A"))
    started.wait(5)
    b = app.service.submit(item, fp, ChatRef("telegram", "B"))
    assert b.joined_running_job and b.job_id == a.job_id
    release.set()
    app.workflow.wait(5)
    assert len(calls) == 1
    assert messenger.texts_for("A") and messenger.texts_for("B")


def test_failed_check_gives_not_sure(tmp_path):
    app = make_app(tmp_path)

    class Broken:
        name = CheckName.MESSAGE

        def run(self, item):
            raise RuntimeError("model is down")

    app.manager.checks = {CheckName.MESSAGE: Broken()}
    item = Item(kind=ItemKind.TEXT, text="hi there")
    sub = app.service.submit(
        item, text_fingerprint(app.fingerprint_key, "hi there"), ChatRef("telegram", "9")
    )
    assert app.service.result(sub.job_id)["outcome"]["verdict"] == "NOT_SURE"
    assert "NOT SURE" in app.messenger.texts_for("9")[-1]


def test_sqlite_store_survives_restart(tmp_path):
    settings = Settings(local_data_dir=str(tmp_path), fingerprint_key="f" * 32)
    app = build_local(settings, messenger=RecordingMessenger(), background=False, use_sandbox=False)
    item = Item(kind=ItemKind.TEXT, text=SCAM)
    fp = text_fingerprint(app.fingerprint_key, SCAM)
    job = app.service.submit(item, fp).job_id
    again = build_local(
        replace(settings), messenger=RecordingMessenger(), background=False, use_sandbox=False
    )
    assert again.service.result(job)["status"] == "DONE"


def test_checks_receive_the_job_id(tmp_path):
    seen = []

    class SpyCheck:
        name = CheckName.MESSAGE

        def run(self, item):
            seen.append(item.extra.get("job_id"))
            return CheckResult("message", True)

    app = make_app(tmp_path)
    app.manager.checks = {CheckName.MESSAGE: SpyCheck()}
    sub = app.service.submit(Item(kind=ItemKind.TEXT, text="hello there"), "fp-job-id", None)
    app.workflow.wait(10)
    assert seen == [sub.job_id]
