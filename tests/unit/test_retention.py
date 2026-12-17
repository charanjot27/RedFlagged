from redflagged.domain.items import ItemKind
from redflagged.domain.retention import DAY, HOUR, is_still_valid, result_ttl
from redflagged.domain.verdict import RULES_VERSION, Verdict


def test_ttls_follow_the_guide():
    assert result_ttl(Verdict.DANGER, ItemKind.LINK) == 30 * DAY
    assert result_ttl(Verdict.NOTHING_BAD_FOUND, ItemKind.LINK) == HOUR
    assert result_ttl(Verdict.NOTHING_BAD_FOUND, ItemKind.APP) == 7 * DAY
    assert result_ttl(Verdict.NOT_SURE, ItemKind.APP) == 0


def test_old_result_ignored_when_rules_or_model_change():
    saved = {"rules_version": RULES_VERSION, "model_version": "m1", "expires_at": 200}
    assert is_still_valid(saved, 100, "m1")
    assert not is_still_valid(saved, 100, "m2")
    assert not is_still_valid({**saved, "rules_version": "old"}, 100, "m1")
    assert not is_still_valid(saved, 300, "m1")
