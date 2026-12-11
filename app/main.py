import sys

from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.config import Settings
from app.methods import build_method
from app.models import NvidiaModels
from app.observability import MeasuredModels, Metrics, Recorder, configure_logging
from app.review_queue import ReviewQueue, build_review_queue
from app.runbooks import load_runbooks
from app.schemas import TriageRequest, TriageResponse
from app.triage import TriageService


def create_app(service: TriageService, metrics: Metrics, has_api_key: bool) -> FastAPI:
    app = FastAPI(title="HPC Log Triage Service")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        """Is the process alive?"""
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        """Is the service set up correctly?

        This does not check the NVIDIA API. If it is down, the service still gives a useful
        answer (human review), and taking every copy of the service offline would not help.
        """
        if not has_api_key:
            raise HTTPException(status_code=503, detail="NVIDIA_API_KEY is not set")
        return {"status": "ready"}

    @app.get("/metrics")
    def prometheus_metrics() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    # A plain function, so that FastAPI runs the blocking model calls in a thread pool.
    @app.post("/triage")
    def triage(request: TriageRequest) -> TriageResponse:
        return service.triage(request.log_line)

    return app


def build_service(
    settings: Settings, metrics: Metrics | None = None, review_queue: ReviewQueue | None = None
) -> TriageService:
    metrics = metrics or Metrics()
    models = MeasuredModels(NvidiaModels(settings), metrics)
    running = {
        "chat_model": settings.chat_model,
        "embedding_model": settings.embedding_model,
        "method": settings.triage_method,
        "runbook_set": settings.runbook_dir.name,
    }
    return TriageService(
        runbooks=load_runbooks(settings.runbook_dir),
        models=models,
        method=build_method(settings.triage_method, models),
        recorder=Recorder(metrics, running),
        runbooks_per_event=settings.runbooks_per_event,
        review_queue=review_queue,
    )


def production_app() -> FastAPI:
    configure_logging(sys.stdout)
    settings = Settings()
    metrics = Metrics()
    has_api_key = bool(settings.nvidia_api_key.get_secret_value())
    # Only the server uses the queue. Evaluations must not fill it with test events.
    service = build_service(settings, metrics, build_review_queue(settings, metrics))
    return create_app(service, metrics, has_api_key)
