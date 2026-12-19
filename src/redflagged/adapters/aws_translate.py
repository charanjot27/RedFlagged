"""Amazon Translate puts our own English evidence reasons into Hindi or Punjabi.

Only our fixed reasons are translated, never the user's message. Results are cached in the
process: the same few hundred reasons repeat all day.
"""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from typing import Any

from redflagged.adapters.aws_errors import call

SUPPORTED = frozenset({"hi", "pa"})
CACHE_SIZE = 2000


class AwsTranslator:
    def __init__(self, client: Any, cache_size: int = CACHE_SIZE) -> None:
        self.client = client
        self.cache_size = cache_size
        self._cache: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._lock = Lock()

    def translate(self, text: str, target_language: str) -> str:
        if target_language not in SUPPORTED or not text.strip():
            return text
        key = (target_language, text)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        resp = call(
            "translate",
            self.client.translate_text,
            Text=text[:5000],
            SourceLanguageCode="en",
            TargetLanguageCode=target_language,
        )
        translated = str(resp.get("TranslatedText", ""))
        with self._lock:
            self._cache[key] = translated
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return translated
