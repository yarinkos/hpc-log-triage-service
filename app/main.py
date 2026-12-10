from fastapi import FastAPI

from app.config import Settings
from app.methods import build_method
from app.models import NvidiaModels
from app.runbooks import load_runbooks
from app.schemas import TriageRequest, TriageResponse
from app.triage import TriageService


def create_app(service: TriageService) -> FastAPI:
    app = FastAPI(title="HPC Log Triage Service")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # A plain function, so that FastAPI runs the blocking model calls in a thread pool.
    @app.post("/triage")
    def triage(request: TriageRequest) -> TriageResponse:
        return service.triage(request.log_line)

    return app


def build_service(settings: Settings) -> TriageService:
    models = NvidiaModels(settings)
    return TriageService(
        runbooks=load_runbooks(settings.runbook_dir),
        models=models,
        method=build_method(settings.triage_method, models),
        runbooks_per_event=settings.runbooks_per_event,
    )


def production_app() -> FastAPI:
    return create_app(build_service(Settings()))
