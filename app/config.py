from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings

from app.schemas import MethodName


class Settings(BaseSettings):
    """Read from environment variables with the same names, in upper case."""

    listen_host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)
    shutdown_timeout_s: int = Field(default=30, ge=0)

    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    chat_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    embedding_model: str = "nvidia/nemotron-3.5-embed-1b"
    triage_method: MethodName = "split"
    model_timeout_s: float = Field(default=15.0, gt=0)
    runbook_dir: Path = Path("runbooks/v1")
    runbooks_per_event: int = Field(default=2, ge=1)

    # At most this many events use the model at the same time, in each pod. More get HTTP 429.
    max_model_events: int = Field(default=8, ge=1)
    # Reuse a decision about an identical event for this long. 0 turns the cache off.
    decision_cache_s: float = Field(default=300, ge=0)
    decision_cache_size: int = Field(default=10_000, ge=1)

    # Optional. If set, events that need a person are also sent to this Amazon SQS queue.
    human_review_queue_url: str = ""
    aws_region: str = "us-east-1"
