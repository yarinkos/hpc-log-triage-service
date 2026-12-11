"""Optional: sends events that need a person to an Amazon SQS queue.

Off unless HUMAN_REVIEW_QUEUE_URL is set. See deploy/aws.
"""

import json
from typing import Any, Protocol

from app.config import Settings
from app.observability import Metrics, describe_error, logger
from app.schemas import TriageResponse


class ReviewQueue(Protocol):
    def send(self, log_line: str, response: TriageResponse) -> None: ...


class SqsReviewQueue:
    def __init__(self, client: Any, url: str, metrics: Metrics) -> None:
        self._client = client
        self._url = url
        self._metrics = metrics

    def send(self, log_line: str, response: TriageResponse) -> None:
        message = {
            "trace_id": response.trace_id,
            "log_line": log_line,
            "explanation": response.explanation,
            "source": response.source,
            "retrieved": [match.id for match in response.retrieved],
        }
        try:
            self._client.send_message(QueueUrl=self._url, MessageBody=json.dumps(message))
        except Exception as error:
            # Broad on purpose: the engineer who asked still gets the answer without the queue.
            self._metrics.review_queue_messages.labels("failed").inc()
            logger.error(
                "review_queue_failed",
                extra={"fields": {"trace_id": response.trace_id, "error": describe_error(error)}},
            )
        else:
            self._metrics.review_queue_messages.labels("sent").inc()


def build_review_queue(settings: Settings, metrics: Metrics) -> ReviewQueue | None:
    if not settings.human_review_queue_url:
        return None

    # Imported here, so that the AWS library is only loaded when the queue is on.
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    # No credentials here: on EKS, Pod Identity provides them.
    client = boto3.client(
        "sqs",
        region_name=settings.aws_region,
        config=Config(
            connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 2, "mode": "standard"}
        ),
    )
    return SqsReviewQueue(client, settings.human_review_queue_url, metrics)
