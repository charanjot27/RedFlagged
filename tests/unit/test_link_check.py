import pytest

from redflagged.adapters.netguard import BlockedAddress
from redflagged.application.checks.link import LinkCheck
from redflagged.application.ports import TransientError
from redflagged.domain.evidence import Strength
from redflagged.domain.items import CheckName, Item, ItemKind
from redflagged.domain.sites import GenuineSites
from redflagged.domain.verdict import Verdict, decide

SITES = GenuineSites.default()


def allow(url):
    return url


def block(url):
    raise BlockedAddress("non-public address 10.0.0.1")


class FakeRunner:
    def __init__(self, report=None, error=None):
        self.report, self.error, self.tasks = report, error, []

    def run(self, task):
        self.tasks.append(task)
        if self.error:
            raise self.error
        return self.report


def page(**overrides):
    report = {
        "final_url": "https://kyc-help.example/step2",
        "title": "Account update",
        "text_excerpt": "Please update your account details to continue using the service.",
        "forms": [],
        "bait_leaks": [],
        "blocked_requests": [],
        "error": None,
    }
    report.update(overrides)
    return report


def check(report=None, error=None, guard=allow, url="https://kyc-help.example/"):
    runner = FakeRunner(report, error)
    result = LinkCheck(runner, SITES, guard=guard).run(
        Item(kind=ItemKind.LINK, url=url, extra={"job_id": "job_test"})
    )
    return result, runner


def test_bait_leak_is_proof_and_danger():
    result, runner = check(
        page(
            forms=[{"step": 1, "fields": ["phone"]}, {"step": 2, "fields": ["otp"]}],
            bait_leaks=[{"field": "otp", "host": "collect.example", "url": "https://collect.example/x"}],
            video_key="evidence/job_test.mp4",
        )
    )
    assert result.check == CheckName.LINK.value and result.completed
    assert result.evidence[0].strength is Strength.PROOF
    assert result.evidence[0].reason == "The page sent the fake OTP we typed to collect.example."
    assert result.video_key == "evidence/job_test.mp4"
    assert decide([result]) is Verdict.DANGER
    task = runner.tasks[0]
    assert task.kind == "link" and task.job_id == "job_test" and task.inputs["bait"] is True


def test_genuine_site_gets_no_bait_and_leaks_are_ignored():
    result, runner = check(
        page(final_url="https://www.onlinesbi.sbi/", bait_leaks=[{"field": "otp", "host": "x"}]),
        url="https://www.onlinesbi.sbi/",
    )
    assert runner.tasks[0].inputs["bait"] is False
    assert all(e.strength is not Strength.PROOF for e in result.evidence)


def test_asks_for_otp_while_claiming_a_bank_is_strong():
    result, _ = check(page(title="SBI KYC", forms=[{"step": 1, "fields": ["otp", "phone"]}]))
    assert [e.strength for e in result.evidence] == [Strength.STRONG]
    assert "sbi.co.in" in result.evidence[0].reason


def test_asks_for_card_without_brand_is_a_clue():
    result, _ = check(page(forms=[{"step": 1, "fields": ["card", "cvv"]}]))
    assert [e.strength for e in result.evidence] == [Strength.CLUE]


def test_redirect_to_lookalike_is_strong():
    result, _ = check(page(final_url="https://paytm-kyc.example.top/"), url="https://bit.ly/abc")
    assert Strength.STRONG in [e.strength for e in result.evidence]


def test_empty_page_is_a_clue():
    result, _ = check(page(text_excerpt="  ", title=""))
    assert result.completed
    assert [e.strength for e in result.evidence] == [Strength.CLUE]
    assert decide([result]) is Verdict.NOT_SURE


def test_harmless_page_gives_nothing():
    result, _ = check(page())
    assert result.completed and result.evidence == ()


def test_blocked_address_is_not_opened():
    result, runner = check(page(), guard=block)
    assert not result.completed and runner.tasks == []
    assert [e.strength for e in result.evidence] == [Strength.CLUE]
    assert decide([result]) is Verdict.NOT_SURE


def test_page_that_never_loaded_fails():
    result, _ = check(page(final_url="", error="net::ERR_NAME_NOT_RESOLVED"))
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE


def test_error_after_load_with_only_clues_fails():
    result, _ = check(page(text_excerpt="", error="time limit reached"))
    assert not result.completed


def test_error_after_proof_keeps_the_proof():
    result, _ = check(page(error="time limit reached", bait_leaks=[{"field": "card", "host": "x.example"}]))
    assert result.completed and result.evidence[0].strength is Strength.PROOF


@pytest.mark.parametrize("error", [RuntimeError("no report"), TimeoutError("slow"), ValueError("bad")])
def test_sandbox_failure_is_a_failed_check(error):
    result, _ = check(error=error)
    assert not result.completed and result.evidence == ()
    assert decide([result]) is Verdict.NOT_SURE


def test_temporary_fault_is_left_to_the_manager_to_retry():
    with pytest.raises(TransientError):
        check(error=TransientError("throttled"))


def test_malformed_report_fails():
    result, _ = check(page(bait_leaks="oops"))
    assert not result.completed


def test_missing_link_fails():
    result = LinkCheck(FakeRunner(page()), SITES, guard=allow).run(Item(kind=ItemKind.LINK))
    assert not result.completed
