import io
import zipfile

from redflagged.adapters.apk_reader import ApkReader
from redflagged.adapters.local_blobs import LocalBlobStore
from redflagged.application.checks.app import AppDisguiseCheck, AppPermissionsCheck, decoy_words
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide
from tests.samples.apk_builder import build_apk, encode_axml, manifest


def _setup(tmp_path, data, filename, mime=None):
    blobs = LocalBlobStore(tmp_path)
    blobs.put("incoming/a", data)
    item = Item(kind=ItemKind.APP, blob_key="incoming/a", filename=filename, mime=mime)
    reader = ApkReader()
    return AppPermissionsCheck(blobs, reader), AppDisguiseCheck(blobs, reader), item


def test_wedding_card_that_reads_sms_is_danger(tmp_path):
    data = build_apk(manifest("com.shaadi.invite", ["android.permission.READ_SMS"], "Wedding Card"))
    perms, disguise, item = _setup(tmp_path, data, "wedding_card.pdf.apk")
    results = [perms.run(item), disguise.run(item)]
    assert all(r.completed for r in results)
    assert [e.strength for r in results for e in r.evidence] == [Strength.STRONG, Strength.STRONG]
    assert decide(results) is Verdict.DANGER
    assert "read your SMS" in results[0].evidence[0].reason


def test_ordinary_app_with_sms_is_only_a_clue(tmp_path):
    data = build_apk(manifest("com.bank.app", ["android.permission.READ_SMS"], "MyBank"))
    perms, disguise, item = _setup(tmp_path, data, "mybank.apk")
    results = [perms.run(item), disguise.run(item)]
    assert results[0].evidence[0].strength is Strength.CLUE
    assert results[1].evidence == ()
    assert decide(results) is Verdict.NOT_SURE


def test_harmless_app_has_no_evidence(tmp_path):
    perms, disguise, item = _setup(tmp_path, build_apk(manifest("com.calc", [], "Calculator")), "calc.apk")
    results = [perms.run(item), disguise.run(item)]
    assert decide(results) is Verdict.NOTHING_BAD_FOUND


def test_mime_mismatch_is_disguise(tmp_path):
    _, disguise, item = _setup(tmp_path, build_apk(manifest("x.y")), "IMG_2024.jpg", mime="image/jpeg")
    result = disguise.run(item)
    assert result.evidence[0].strength is Strength.STRONG


def test_zip_bomb_makes_permissions_check_fail_not_pass(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", encode_axml(manifest("a.b")))
        zf.writestr("bomb", b"\x00" * (20 * 1024 * 1024))
    perms, _, item = _setup(tmp_path, buf.getvalue(), "card.apk")
    result = perms.run(item)
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE


def test_not_an_app_fails(tmp_path):
    perms, disguise, item = _setup(tmp_path, b"%PDF-1.4", "card.pdf")
    assert not perms.run(item).completed
    assert not disguise.run(item).completed


def test_missing_blob_fails(tmp_path):
    perms, _, _ = _setup(tmp_path, b"x", "a.apk")
    assert not perms.run(Item(kind=ItemKind.APP)).completed


def test_decoy_words_in_many_languages():
    assert decoy_words("shaadi_nimantran.apk")
    assert decoy_words("शादी कार्ड.apk")
    assert decoy_words("ਸ਼ਾਦੀ ਕਾਰਡ")
    assert not decoy_words("calculator.apk")
