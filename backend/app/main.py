import asyncio
import contextlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from app.core.config import settings, validate_runtime_security
from app.core.database import SessionLocal
from app.core.security import hash_pin, redact_sensitive
from app.api.endpoints import auth, voice, orders, inventory, customers, approvals, tally, dashboard, settings as settings_endpoint, onboarding, intake, learning, telemetry
from app.models.models import Distributor, User, Warehouse
from app.seed_data import seed_database
from app.services.tally_service import run_due_tally_retries


def ensure_initial_owner() -> None:
    """Create a minimal owner account on an empty non-demo database so operators are never locked out."""
    db = SessionLocal()
    try:
        if db.query(User).count() > 0:
            return
        dist = db.query(Distributor).first()
        if not dist:
            dist = Distributor(code="PILOT-01", name="Primary Wholesaler", city="Delhi NCR", state="Delhi")
            db.add(dist)
            db.flush()
        if db.query(Warehouse).filter(Warehouse.distributor_id == dist.id).count() == 0:
            db.add(Warehouse(distributor_id=dist.id, code="MAIN", name="Main Godown", city="Delhi", address="Delhi"))
        owner_pin = os.environ.get("INITIAL_OWNER_PIN", "9999")
        db.add(
            User(
                distributor_id=dist.id,
                username="owner",
                full_name="Business Owner",
                role="owner",
                pin_hash=hash_pin(owner_pin),
            )
        )
        db.commit()
    finally:
        db.close()


async def _tally_background_retry_loop() -> None:
    poll = max(5, int(settings.TALLY_RETRY_POLL_SECONDS))
    while True:
        await asyncio.sleep(poll)
        if settings.TALLY_SIMULATION_MODE:
            continue
        db = SessionLocal()
        try:
            run_due_tally_retries(db, worker_id="lifespan-tally-worker")
        except Exception:
            db.rollback()
        finally:
            db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_runtime_security(settings)
    retry_task: asyncio.Task | None = None
    if settings.APP_ENV != "test":
        if settings.ALLOW_DEMO_SEED:
            seed_database()
        else:
            ensure_initial_owner()
        if not settings.TALLY_SIMULATION_MODE:
            retry_task = asyncio.create_task(_tally_background_retry_loop())
    try:
        yield
    finally:
        if retry_task is not None:
            retry_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await retry_task


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Voice-First Wholesale Sales-Order Execution Platform for Indian Electrical Wholesalers",
    lifespan=lifespan,
)

# Restrict CORS to configured local/trusted origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(Exception)
async def safe_exception_handler(_request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": redact_sensitive(f"Internal server error: {type(exc).__name__}")},
    )

# Include API Routers under /api/v1
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(voice.router, prefix=settings.API_V1_STR)
app.include_router(orders.router, prefix=settings.API_V1_STR)
app.include_router(inventory.router, prefix=settings.API_V1_STR)
app.include_router(customers.router, prefix=settings.API_V1_STR)
app.include_router(approvals.router, prefix=settings.API_V1_STR)
app.include_router(tally.router, prefix=settings.API_V1_STR)
app.include_router(dashboard.router, prefix=settings.API_V1_STR)
app.include_router(settings_endpoint.router, prefix=settings.API_V1_STR)
app.include_router(onboarding.router, prefix=settings.API_V1_STR)
app.include_router(intake.router, prefix=settings.API_V1_STR)
app.include_router(learning.router, prefix=settings.API_V1_STR)
app.include_router(telemetry.router, prefix=settings.API_V1_STR)


@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.PROJECT_NAME, "version": settings.VERSION}


def _resolve_frontend_dist() -> Path:
    if settings.FRONTEND_DIST_DIR:
        return Path(settings.FRONTEND_DIST_DIR).resolve()
    return (Path(__file__).resolve().parent.parent.parent / "frontend" / "dist").resolve()


@app.get("/", include_in_schema=False)
@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend_spa(full_path: str = ""):
    if full_path.startswith("api/") or full_path in ("api", "docs", "redoc", "openapi.json", "health"):
        raise HTTPException(status_code=404, detail="Not Found")

    dist_dir = _resolve_frontend_dist()
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend bundle not built")

    if full_path:
        candidate = (dist_dir / full_path).resolve()
        if candidate.is_relative_to(dist_dir) and candidate.is_file():
            return FileResponse(str(candidate))
    return FileResponse(str(index_file))
