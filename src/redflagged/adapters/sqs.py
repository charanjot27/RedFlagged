"""The work queue between the webhook and the dispatcher: a sudden rush cannot lose messages."""

from __future__ import annotations

from typing import Any


class SqsQueue:
    def __init__(self, client: Any, url: str) -> None:
        self.client = client
        self.url = url

    def send(self, body: str) -> str:
        resp = self.client.send_message(QueueUrl=self.url, MessageBody=body)
        return str(resp["MessageId"])
