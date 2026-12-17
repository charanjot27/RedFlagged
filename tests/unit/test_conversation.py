import logging

from redflagged.domain.items import ItemKind
from tests.helpers import make_app, update

SCAM = "Dear customer your SBI KYC is pending, account will be blocked today. Share the OTP sent to you now"


def agreed(tmp_path, **settings):
    app = make_app(tmp_path, **settings)
    app.conversation.handle_update(update(1, "/agree"))
    app.messenger.texts.clear()
    return app


def test_consent_is_required_first(tmp_path):
    app = make_app(tmp_path)
    app.conversation.handle_update(update(1, SCAM))
    assert "/agree" in app.messenger.texts_for("7")[0]
    app.conversation.handle_update(update(2, "/start"))
    app.conversation.handle_update(update(3, "/agree"))
    assert app.store.get_user("7")["consent_at"] > 0


def test_scam_text_gets_a_reply(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(2, SCAM))
    texts = app.messenger.texts_for("7")
    assert any("DANGER" in t or "NOT SURE" in t for t in texts)


def test_repeated_update_is_handled_once(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(5, SCAM))
    count = len(app.messenger.texts)
    app.conversation.handle_update(update(5, SCAM))
    assert len(app.messenger.texts) == count


def test_rate_limit(tmp_path):
    app = agreed(tmp_path, checks_per_hour=1)
    app.conversation.handle_update(update(2, "hello there my friend how are you"))
    app.conversation.handle_update(update(3, "another message for you here"))
    assert "limit" in app.messenger.texts_for("7")[-1]


def test_file_too_big_is_never_downloaded(tmp_path):
    app = agreed(tmp_path, max_file_mb=1)
    doc = {"file_id": "f1", "file_name": "card.apk", "file_size": 5_000_000}
    app.conversation.handle_update(update(2, document=doc))
    assert "too big" in app.messenger.texts_for("7")[-1]
    assert app.extras["files"].calls == []


def test_delete_erases_user(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(2, "/delete"))
    assert app.store.get_user("7") is None


def test_language_change(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(2, "/lang_hi"))
    assert app.store.get_user("7")["language"] == "hi"
    assert "हिन्दी" in app.messenger.texts_for("7")[-1]


def test_groups_are_ignored(tmp_path):
    app = make_app(tmp_path)
    app.conversation.handle_update(update(1, SCAM, chat_type="group"))
    assert app.messenger.texts == []


def test_link_vs_text_routing(tmp_path):
    app = agreed(tmp_path)
    submitted = []
    real = app.service.submit
    app.service.submit = lambda item, fp, chat=None: submitted.append(item) or real(item, fp, chat)
    app.conversation.handle_update(update(2, "https://example.com/win"))
    app.conversation.handle_update(
        update(3, "Look at this amazing offer from the bank today https://example.com/x")
    )
    assert submitted[0].kind is ItemKind.LINK and submitted[0].url == "https://example.com/win"
    assert submitted[1].kind is ItemKind.TEXT and submitted[1].url == "https://example.com/x"


def test_documents_and_photos_are_classified(tmp_path):
    app = agreed(tmp_path)
    app.extras["files"].files.update({"apk": b"PK-not-really", "img": b"\xff\xd8jpeg", "zip": b"PK"})
    submitted = []
    real = app.service.submit
    app.service.submit = lambda item, fp, chat=None: submitted.append(item) or real(item, fp, chat)
    app.conversation.handle_update(
        update(2, document={"file_id": "apk", "file_name": "Wedding Card.apk", "file_size": 10})
    )
    app.conversation.handle_update(
        update(
            3,
            photo=[{"file_id": "x", "width": 1, "height": 1}, {"file_id": "img", "width": 9, "height": 9}],
            caption="today",
        )
    )
    app.conversation.handle_update(
        update(4, document={"file_id": "zip", "file_name": "skill.zip"}, caption="deploys")
    )
    assert [i.kind for i in submitted] == [ItemKind.APP, ItemKind.PHOTO, ItemKind.TOOL]
    assert submitted[1].caption == "today" and submitted[2].declared_purpose == "deploys"
    assert all(i.blob_key.startswith("incoming/") for i in submitted)


def test_voice_notes_are_unsupported(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(2, voice={"file_id": "v"}))
    assert "I can check" in app.messenger.texts_for("7")[-1]


def test_number_reports_are_counted_once_per_person(tmp_path):
    app = agreed(tmp_path)
    app.conversation.handle_update(update(2, "/report +91 98765 43210"))
    app.conversation.handle_update(update(3, "/report 9876543210"))
    assert "1 people" in app.messenger.texts_for("7")[-1]
    app.conversation.handle_update(update(4, "/report 12"))
    assert "/report" in app.messenger.texts_for("7")[-1]


def test_message_text_and_numbers_never_logged(tmp_path, caplog):
    app = agreed(tmp_path)
    with caplog.at_level(logging.DEBUG):
        app.conversation.handle_update(update(2, SCAM + " 482913"))
        app.conversation.handle_update(update(3, "/report 9876543210"))
    logged = caplog.text
    assert "482913" not in logged and "KYC" not in logged and "9876543210" not in logged
