import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app import config
from app.db import close_pool, get_pool
from app.routers import auth, projects, tasks

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────────
    pool = await get_pool()
    logger.info("database connected")

    # Run migrations via SQL files
    # In Docker the working dir is /app; migrations are at /app/migrations/
    # When running locally from backend/, they are at ../../migrations/
    for candidate in [
        os.path.join(os.getcwd(), "migrations", "000001_init.up.sql"),
        os.path.join(os.path.dirname(__file__), "..", "..", "migrations", "000001_init.up.sql"),
    ]:
        if os.path.exists(candidate):
            up_file = candidate
            break
    else:
        up_file = None

    if up_file:
        with open(up_file) as f:
            sql = f.read()
        logger.info(f"running migrations from {up_file}")
        # Execute each statement individually so partial failures don't block the rest
        stmts = [s.strip() for s in sql.split(";") if s.strip()]
        for stmt in stmts:
            try:
                await pool.execute(stmt)
            except Exception as e:
                msg = str(e)
                if "already exists" in msg or "DuplicateObject" in msg:
                    pass  # idempotent
                else:
                    logger.error(f"migration stmt error: {e}\nSQL: {stmt[:80]}")
        logger.info("migrations applied")

    if config.SEED:
        from app import seed
        await seed.run(pool)
        logger.info("seed complete")

    logger.info(f"api started on port {config.API_PORT}")
    yield

    # ── Shutdown ──────────────────────────────────────────────────────────
    await close_pool()
    logger.info("shutdown complete")


app = FastAPI(title="TaskFlow API", lifespan=lifespan)


# ── Global exception handlers ─────────────────────────────────────────────

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    fields = {}
    for error in exc.errors():
        loc = error.get("loc", [])
        field = str(loc[-1]) if loc else "body"
        fields[field] = error.get("msg", "invalid").replace("Value error, ", "")
    return JSONResponse(
        status_code=400,
        content={"error": "validation failed", "fields": fields},
    )


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(status_code=404, content={"error": "not found"})


# ── Routes ────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"ok": True}


app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(tasks.router)
