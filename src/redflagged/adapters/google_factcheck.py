"""Google Fact Check Tools API (claims:search). Needs an API key from Google Cloud."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from redflagged.application.ports import FactCheckHit, TransientError

ENDPOINT = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
_LANGS = {"en": "en", "hi": "hi", "pa": "pa", "hinglish": "hi"}


class GoogleFactCheckSearch:
    def __init__(self, api_key: str, timeout: float = 8, page_size: int = 10) -> None:
        if not api_key:
            raise ValueError("Google Fact Check API key is required")
        self.api_key = api_key
        self.timeout = timeout
        self.page_size = page_size

    def search(self, claim: str, language: str) -> list[FactCheckHit]:
        hits = self._query(claim, _LANGS.get(language))
        if not hits and language != "en":
            hits = self._query(claim, None)  # many Indian fact-checks are filed in English
        return hits

    def _query(self, claim: str, language: str | None) -> list[FactCheckHit]:
        params = {"query": claim[:500], "pageSize": str(self.page_size), "key": self.api_key}
        if language:
            params["languageCode"] = language
        url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:  # noqa: S310
                data = json.loads(resp.read(2_000_000))
        except urllib.error.HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                raise TransientError(f"fact-check API returned {exc.code}") from exc
            raise
        except (TimeoutError, urllib.error.URLError) as exc:
            raise TransientError(f"fact-check API unreachable: {exc}") from exc
        return parse_response(data)


def parse_response(data: dict[str, Any]) -> list[FactCheckHit]:
    hits: list[FactCheckHit] = []
    for claim in data.get("claims", []) or []:
        for review in claim.get("claimReview", []) or []:
            url = str(review.get("url") or "")
            if not url:
                continue
            publisher = review.get("publisher") or {}
            hits.append(
                FactCheckHit(
                    claim=str(claim.get("text") or ""),
                    rating=str(review.get("textualRating") or ""),
                    publisher=str(publisher.get("name") or publisher.get("site") or ""),
                    publisher_site=str(publisher.get("site") or ""),
                    url=url,
                    language=str(review.get("languageCode") or ""),
                    date=str(review.get("reviewDate") or claim.get("claimDate") or ""),
                )
            )
    return hits
