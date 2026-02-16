from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1 import flags
from app.core.clickhouse import close_clickhouse, init_clickhouse
from app.core.db import engine
from app.core.init_db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Startup
    await init_db(engine)
    await init_clickhouse()
    yield
    # Shutdown
    await close_clickhouse()


app = FastAPI(title="A/B_app", lifespan=lifespan)

app.include_router(flags.router)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "A/B_app", "status": "ok"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/ready")
def ready() -> dict[str, str]:
    return {"status": "ready"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=80)
