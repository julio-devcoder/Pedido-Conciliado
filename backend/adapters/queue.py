from __future__ import annotations

import json
from typing import Any, Protocol

import boto3


class QueuePublishError(Exception):
    """Raised when publishing a message to SQS fails."""


class QueuePublisher(Protocol):
    def publish(self, message: dict[str, Any]) -> None: ...


class SqsQueuePublisher:
    def __init__(self, queue_url: str, region_name: str | None = None) -> None:
        self._queue_url = queue_url
        self._client = boto3.client("sqs", region_name=region_name)

    def publish(self, message: dict[str, Any]) -> None:
        try:
            self._client.send_message(
                QueueUrl=self._queue_url,
                MessageBody=json.dumps(message),
            )
        except Exception as exc:
            raise QueuePublishError(f"Failed to send message to SQS: {type(exc).__name__}") from exc


class InMemoryQueuePublisher:
    def __init__(self, fail_next: bool = False) -> None:
        self.messages: list[dict[str, Any]] = []
        self.fail_next = fail_next

    def publish(self, message: dict[str, Any]) -> None:
        if self.fail_next:
            self.fail_next = False
            raise QueuePublishError("Simulated SQS publish failure")
        self.messages.append(message)
