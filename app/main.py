"""FastAPI entry point: JSON API, demo board routes and the single-page UI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, repository as repo
from .config import Settings
from .db import Database
from .demo_board import router as demo_board_router
from .scheduler import FetchScheduler
from .security import Vault
from .services import AppServices, ServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)
log = logging.getLogger("applypilot")

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.db_path)
    db.init()
    vault = Vault(settings)
    services = AppServices(settings, db, vault)
    scheduler = FetchScheduler(services)
    services.scheduler = scheduler

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler.start()
        try:
            yield
        finally:
            scheduler.shutdown()

    app = FastAPI(title="ApplyPilot", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    app.state.db = db
    app.state.vault = vault
    app.state.services = services
    app.state.scheduler = scheduler

    # ------------------------------------------------------------------ errors

    @app.exception_handler(ServiceError)
    async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, **exc.extra})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"Unexpected server error ({type(exc).__name__}). Check the app logs."})

    # ------------------------------------------------------------------- misc

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/meta")
    def meta(request: Request) -> dict:
        s: Settings = request.app.state.settings
        return {
            "name": "ApplyPilot",
            "version": __version__,
            "ai": {"configured": s.llm_configured, "model": s.llm_model},
            "limits": {"max_upload_mb": s.max_upload_bytes // (1024 * 1024)},
            "headless": s.headless,
            "data_dir": str(s.data_dir),
        }

    @app.get("/api/dashboard")
    def dashboard(request: Request) -> dict:
        return request.app.state.services.dashboard()

    @app.get("/api/events")
    def events(request: Request, limit: int = Query(40, ge=1, le=200)) -> dict:
        return {"events": request.app.state.services.list_events(limit)}

    # ---------------------------------------------------------------- profile

    @app.get("/api/profile")
    def get_profile(request: Request) -> dict:
        return {"profile": request.app.state.services.get_profile()}

    @app.put("/api/profile")
    def put_profile(request: Request, payload: dict = Body(...)) -> dict:
        return {"profile": request.app.state.services.save_profile(payload)}

    # ---------------------------------------------------------------- resumes

    @app.get("/api/resumes")
    def list_resumes(request: Request) -> dict:
        return {"resumes": request.app.state.services.list_resumes()}

    @app.post("/api/resumes")
    async def upload_resume(request: Request, file: UploadFile = File(...)) -> dict:
        settings: Settings = request.app.state.settings
        data = await file.read(settings.max_upload_bytes + 1)
        resume = request.app.state.services.upload_resume(file.filename or "resume", data, file.content_type)
        return {"resume": resume, "resumes": request.app.state.services.list_resumes()}

    @app.get("/api/resumes/{resume_id}")
    def get_resume(request: Request, resume_id: int) -> dict:
        resume = request.app.state.services.get_resume(resume_id)
        if not resume:
            raise ServiceError(404, "Resume not found.")
        return {"resume": resume}

    @app.post("/api/resumes/{resume_id}/primary")
    def make_primary(request: Request, resume_id: int) -> dict:
        resume = request.app.state.services.set_primary_resume(resume_id)
        return {"resume": resume, "resumes": request.app.state.services.list_resumes()}

    @app.delete("/api/resumes/{resume_id}")
    def delete_resume(request: Request, resume_id: int) -> dict:
        request.app.state.services.delete_resume(resume_id)
        return {"ok": True, "resumes": request.app.state.services.list_resumes()}

    @app.get("/api/resumes/{resume_id}/file")
    def resume_file(request: Request, resume_id: int) -> FileResponse:
        row = repo.get_resume_row(request.app.state.db, resume_id)
        if not row:
            raise ServiceError(404, "Resume not found.")
        path = request.app.state.services._abs(row["stored_path"])
        if not path or not path.exists():
            raise ServiceError(404, "Resume file is missing from disk.")
        return FileResponse(path, filename=row["filename"], media_type=row["mime_type"] or "application/octet-stream")

    # -------------------------------------------------------------- platforms

    @app.get("/api/platforms")
    def list_platforms(request: Request) -> dict:
        return request.app.state.services.list_platforms()

    @app.post("/api/platforms")
    def create_platform(request: Request, payload: dict = Body(...)) -> dict:
        return {"account": request.app.state.services.create_account(payload)}

    @app.put("/api/platforms/{account_id}")
    def update_platform(request: Request, account_id: int, payload: dict = Body(...)) -> dict:
        return {"account": request.app.state.services.update_account(account_id, payload)}

    @app.delete("/api/platforms/{account_id}")
    def delete_platform(request: Request, account_id: int) -> dict:
        request.app.state.services.delete_account(account_id)
        return {"ok": True}

    # ------------------------------------------------------------------ fetch

    @app.post("/api/fetch")
    def start_fetch(request: Request) -> dict:
        started = request.app.state.services.start_fetch(trigger="manual")
        return {"started": started, "running": True if started else request.app.state.services.fetch_status()["running"]}

    @app.get("/api/fetch/status")
    def fetch_status(request: Request) -> dict:
        return request.app.state.services.fetch_status()

    # ------------------------------------------------------------------- jobs

    @app.get("/api/jobs")
    def list_jobs(
        request: Request,
        min_score: float = Query(0, ge=0, le=100),
        status: str | None = Query(None),
        platform: str | None = Query(None),
        q: str | None = Query(None),
        include_ignored: bool = Query(False),
        limit: int = Query(200, ge=1, le=500),
        offset: int = Query(0, ge=0),
        sort: str = Query("score"),
    ) -> dict:
        return request.app.state.services.list_jobs(
            min_score=min_score, status=status or None, platform=platform or None, q=(q or "").strip() or None,
            include_ignored=include_ignored, limit=limit, offset=offset, sort=sort,
        )

    @app.post("/api/jobs/rescore")
    def rescore_all(request: Request) -> dict:
        count = request.app.state.services.rescore_all_jobs()
        return {"rescored": count}

    @app.get("/api/jobs/{job_id}")
    def get_job(request: Request, job_id: int) -> dict:
        return {"job": request.app.state.services.get_job_detail(job_id)}

    @app.patch("/api/jobs/{job_id}")
    def patch_job(request: Request, job_id: int, payload: dict = Body(...)) -> dict:
        job = request.app.state.services.update_job_status(job_id, str(payload.get("status") or ""))
        return {"job": job}

    @app.post("/api/jobs/{job_id}/rescore")
    def rescore_job(request: Request, job_id: int) -> dict:
        return {"job": request.app.state.services.rescore_job(job_id)}

    @app.post("/api/jobs/{job_id}/tailor")
    def tailor_job(request: Request, job_id: int, payload: dict | None = Body(default=None)) -> dict:
        payload = payload or {}
        tailored = request.app.state.services.tailor_for_job(job_id, use_ai=bool(payload.get("use_ai")), resume_id=payload.get("resume_id"))
        return {"tailored": tailored}

    @app.post("/api/jobs/{job_id}/prepare")
    def prepare_application(request: Request, job_id: int, payload: dict | None = Body(default=None)) -> dict:
        payload = payload or {}
        app_data = request.app.state.services.prepare_application(
            job_id,
            tailor_first=bool(payload.get("tailor_first")),
            use_tailored=bool(payload.get("use_tailored", True)),
            use_ai=bool(payload.get("use_ai")),
            resume_id=payload.get("resume_id"),
            tailored_resume_id=payload.get("tailored_resume_id"),
        )
        return {"application": app_data}

    @app.post("/api/jobs/{job_id}/manual")
    def manual_application(request: Request, job_id: int) -> dict:
        return {"application": request.app.state.services.manual_application(job_id)}

    # --------------------------------------------------------------- tailored

    @app.get("/api/tailored/{tailored_id}")
    def get_tailored(request: Request, tailored_id: int) -> dict:
        t = repo.get_tailored(request.app.state.db, tailored_id)
        if not t:
            raise ServiceError(404, "Tailored resume not found.")
        return {"tailored": request.app.state.services.tailored_public(t)}

    @app.get("/api/tailored/{tailored_id}/download/{fmt}")
    def download_tailored(request: Request, tailored_id: int, fmt: str) -> FileResponse:
        if fmt not in {"pdf", "docx"}:
            raise ServiceError(400, "Format must be pdf or docx.")
        path, filename = request.app.state.services.tailored_file(tailored_id, fmt)
        media = "application/pdf" if fmt == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        return FileResponse(path, filename=filename, media_type=media)

    # ----------------------------------------------------------- applications

    @app.get("/api/applications")
    def list_applications(request: Request, status: str | None = Query(None)) -> dict:
        return {"applications": request.app.state.services.list_applications(status=status or None)}

    @app.get("/api/applications/{app_id}")
    def get_application(request: Request, app_id: int) -> dict:
        return {"application": request.app.state.services.get_application(app_id)}

    @app.put("/api/applications/{app_id}/fields")
    def update_fields(request: Request, app_id: int, payload: dict = Body(...)) -> dict:
        return {"application": request.app.state.services.update_application_fields(app_id, payload.get("fields") or [])}

    @app.post("/api/applications/{app_id}/approve")
    def approve_application(request: Request, app_id: int, payload: dict | None = Body(default=None)) -> dict:
        payload = payload or {}
        return {"application": request.app.state.services.approve_application(app_id, payload.get("fields"))}

    @app.post("/api/applications/{app_id}/withdraw")
    def withdraw_application(request: Request, app_id: int) -> dict:
        return {"application": request.app.state.services.withdraw_application(app_id)}

    @app.post("/api/applications/{app_id}/mark-applied")
    def mark_manual_applied(request: Request, app_id: int) -> dict:
        return {"application": request.app.state.services.mark_manual_applied(app_id)}

    @app.get("/api/applications/{app_id}/screenshot/{which}")
    def application_screenshot(request: Request, app_id: int, which: str) -> FileResponse:
        if which not in {"before", "after"}:
            raise ServiceError(400, "Screenshot must be before or after.")
        path = request.app.state.services.application_screenshot(app_id, which)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})

    # --------------------------------------------------------------- settings

    @app.get("/api/settings")
    def get_settings(request: Request) -> dict:
        s = request.app.state.settings
        return {"settings": request.app.state.services.get_runtime_settings(), "ai": {"configured": s.llm_configured, "model": s.llm_model}, "next_run": request.app.state.scheduler.next_run()}

    @app.put("/api/settings")
    def put_settings(request: Request, payload: dict = Body(...)) -> dict:
        saved = request.app.state.services.save_runtime_settings(payload)
        return {"settings": saved, "next_run": request.app.state.scheduler.next_run()}

    # -------------------------------------------------------------- quickstart

    @app.post("/api/quickstart")
    def quickstart(request: Request) -> dict:
        return request.app.state.services.quickstart()

    @app.get("/api/demo/submissions")
    def demo_submissions(request: Request, limit: int = Query(50, ge=1, le=200)) -> dict:
        return {"submissions": repo.list_demo_submissions(request.app.state.db, limit)}

    # ------------------------------------------------------------------- demo

    app.include_router(demo_board_router)

    # ------------------------------------------------------------------ frontend

    STATIC_DIR.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> Response:
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            return HTMLResponse("<h1>ApplyPilot</h1><p>UI assets are missing. Run from the project root.</p>")
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> Response:
        f = STATIC_DIR / "favicon.svg"
        if f.exists():
            return FileResponse(f, media_type="image/svg+xml")
        return Response(status_code=204)

    return app


app = create_app()
