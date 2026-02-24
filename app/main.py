from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import main_router
from app.core.clickhouse import close_clickhouse, get_clickhouse, init_clickhouse
from app.core.db import engine
from app.core.exceptions import register_exception_handlers
from app.core.init_db import init_db, seed_admin, seed_default_metrics, seed_event_types
from app.core.runtime_metrics import inc_runtime_metric
from app.utils.logging_utils import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_db(engine)
    await init_clickhouse()
    await seed_admin()
    await seed_event_types()
    await seed_default_metrics()
    yield
    # Shutdown
    await close_clickhouse()


app = FastAPI(title="A/B_app", lifespan=lifespan)
configure_logging()
register_exception_handlers(app)


@app.middleware("http")
async def runtime_metrics_middleware(request: Request, call_next):
    inc_runtime_metric("requests_total", 1)
    try:
        response = await call_next(request)
    except Exception:
        inc_runtime_metric("errors_total", 1)
        raise
    if response.status_code >= 400:
        inc_runtime_metric("errors_total", 1)
    return response


app.include_router(main_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "A/B_app", "status": "ok"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/ready")
async def ready() -> JSONResponse:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        ch_client = await get_clickhouse()
        await ch_client.execute("SELECT 1")
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "details": str(exc)},
        )
    return JSONResponse(status_code=200, content={"status": "ready"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=80)
