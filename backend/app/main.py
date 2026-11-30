"""FastAPI application: routers, CORS, and one error shape ({"detail": "..."}) for everything."""
from __future__ import annotations

import logging
import asyncio
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import services
from .geometry import GeometryError, TooLarge
from .limits import TooMany
from .routes import chat, jobs, workspace
from .store import Conflict, NotFound

log = logging.getLogger(__name__)
settings = services.SETTINGS


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(_clean_daily())
    yield
    task.cancel()


CLEAN_EVERY_S = 24 * 3600


async def _clean_daily() -> None:
    """Remove idle workspaces at start-up and then once a day."""
    while True:
        try:
            removed = await run_in_threadpool(services.remove_idle_workspaces)
            if removed:
                log.info("removed %d idle workspaces", removed)
        except Exception:  # never let the cleaner stop the app
            log.exception("idle workspace clean-up failed")
        await asyncio.sleep(CLEAN_EVERY_S)


app = FastAPI(title="PrintReady", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)
app.include_router(workspace.router)
app.include_router(jobs.router)
app.include_router(chat.router)


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


@app.exception_handler(TooLarge)
def _too_large(_: Request, exc: TooLarge) -> JSONResponse:
    return _error(413, str(exc))


@app.exception_handler(GeometryError)
def _geometry(_: Request, exc: GeometryError) -> JSONResponse:
    return _error(400, str(exc))


@app.exception_handler(services.BadRequest)
def _bad(_: Request, exc: services.BadRequest) -> JSONResponse:
    return _error(400, str(exc))


@app.exception_handler(NotFound)
def _missing(_: Request, exc: NotFound) -> JSONResponse:
    return _error(404, str(exc))


@app.exception_handler(Conflict)
def _conflict(_: Request, exc: Conflict) -> JSONResponse:
    return _error(409, str(exc))


@app.exception_handler(TooMany)
def _too_many(_: Request, exc: TooMany) -> JSONResponse:
    return _error(429, str(exc))


@app.exception_handler(RequestValidationError)
def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    err = exc.errors()[0] if exc.errors() else {"loc": (), "msg": "invalid request"}
    where = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path"))
    return _error(422, f"{where + ': ' if where else ''}{err.get('msg', 'invalid request')}")


@app.get("/api/health")
def health() -> dict[str, object]:
    from .planning.slicer import SLICER
    return {"ok": True, "assistant": bool(settings.anthropic_api_key), "slicer": shutil.which(SLICER) is not None,
            "max_upload_mb": round(settings.max_upload_bytes / 1_048_576), "max_triangles": settings.max_triangles}
