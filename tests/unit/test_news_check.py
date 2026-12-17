import pytest

from redflagged.adapters.google_factcheck import parse_response
from redflagged.application.checks.news import NewsCheck, jaccard, pick_claim
from redflagged.application.ports import FactCheckHit
from redflagged.domain.evidence import Strength
from redflagged.domain.items import Item, ItemKind
from redflagged.domain.verdict import Verdict, decide

FORWARD = (
    "BREAKING: Government announced free laptops for all students from next month. "
    "Forward to all groups urgently! Register at http://free-laptop-yojana.example"
)


class Search:
    def __init__(self, hits=None, error=None):
        self.hits = hits or []
        self.error = error
        self.queries = []

    def search(self, claim, language):
        self.queries.append(claim)
        if self.error:
            raise self.error
        return self.hits


def hit(url="https://www.boomlive.in/fact-check/free-laptop", rating="False", claim=None, publisher="BOOM"):
    return FactCheckHit(
        claim=claim or "Government announced free laptops for all students",
        rating=rating,
        publisher=publisher,
        publisher_site="",
        url=url,
    )


def item(text=FORWARD):
    return Item(kind=ItemKind.TEXT, text=text)


def strong(result):
    return [e for e in result.evidence if e.strength is Strength.STRONG]


def test_trusted_false_rating_is_strong_with_its_own_link():
    result = NewsCheck(Search([hit()])).run(item())
    [ev] = strong(result)
    assert "BOOM" in ev.reason
    assert ev.details["url"] == "https://www.boomlive.in/fact-check/free-laptop"


def test_untrusted_publisher_is_ignored():
    result = NewsCheck(Search([hit(url="https://random-blog.example/post")])).run(item())
    assert not strong(result)


def test_true_rating_is_not_proof():
    assert not strong(NewsCheck(Search([hit(rating="True")])).run(item()))


def test_unrelated_fact_check_is_ignored():
    other = hit(claim="Cricket team captain resigns after loss")
    assert not strong(NewsCheck(Search([other])).run(item()))


def test_stance_model_is_used_when_given():
    class Stance:
        def stance(self, a, b):
            return ("unrelated", 0.9)

    assert not strong(NewsCheck(Search([hit()]), stance=Stance()).run(item()))


def test_tone_is_only_a_clue_and_no_hit_completes():
    result = NewsCheck(Search([])).run(item())
    assert result.completed
    assert result.evidence and all(e.strength is Strength.CLUE for e in result.evidence)
    assert decide([result]) is Verdict.NOT_SURE


def test_calm_unchecked_news_is_nothing_found():
    result = NewsCheck(Search([])).run(
        item("The library has extended its opening hours to 8 pm on weekdays.")
    )
    assert result.completed and not result.evidence
    assert decide([result]) is Verdict.NOTHING_BAD_FOUND


def test_young_domain_is_a_clue():
    class Age:
        def age_days(self, domain):
            return 5

    result = NewsCheck(Search([]), domain_age=Age()).run(item())
    assert any("days old" in e.reason for e in result.evidence)


@pytest.mark.parametrize("search", [None, Search(error=RuntimeError("down"))])
def test_search_missing_or_down_fails_the_check(search):
    result = NewsCheck(search).run(item())
    assert not result.completed
    assert decide([result]) is Verdict.NOT_SURE


def test_claim_extractor_failure_falls_back():
    class Broken:
        def extract(self, text, language):
            raise RuntimeError("bedrock down")

    search = Search([hit()])
    NewsCheck(search, claims=Broken()).run(item())
    assert search.queries and "laptops" in search.queries[0]


def test_helpers():
    assert pick_claim("Hi. Government announced free laptops for all students. Bye now ok.").startswith(
        "Government"
    )
    assert jaccard("free laptops for students", "students get free laptops") > 0.5


def test_parse_google_response_skips_reviews_without_url():
    data = {
        "claims": [
            {
                "text": "claim",
                "claimReview": [
                    {
                        "publisher": {"name": "BOOM", "site": "boomlive.in"},
                        "url": "https://boomlive.in/x",
                        "textualRating": "False",
                    },
                    {"publisher": {"name": "X"}, "textualRating": "False"},
                ],
            }
        ]
    }
    hits = parse_response(data)
    assert len(hits) == 1 and hits[0].publisher == "BOOM"
