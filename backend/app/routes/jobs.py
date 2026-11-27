"""Jobs: upload, read, change, plan, download. Each route only parses, calls a service and shapes the reply."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import services
from ..auth import workspace
from ..db import Workspace
from ..geometry import TooLarge
from ..jobs import Job
from ..schemas import OrientationCandidate

router = APIRouter(prefix="/api/jobs")
NO_CACHE = {"Cache-Control": "no-store"}


class Versioned(BaseModel):
    version: int = Field(ge=1, description="The job version this change is based on")


class SettingsPatch(Versioned):
    changes: dict[str, Any]


class ContextPatch(Versioned):
    context: dict[str, Any]


class ScaleBody(Versioned):
    factor: float = Field(gt=0, le=10_000)


class RenameBody(Versioned):
    name: str = Field(min_length=1, max_length=200)


class SampleBody(BaseModel):
    file: str = Field(min_length=1, max_length=120)


@router.get("")
def list_jobs(ws: Workspace = Depends(workspace)) -> list[dict[str, Any]]:
    return services.list_jobs(ws)


@router.post("")
async def upload(file: UploadFile = File(...), ws: Workspace = Depends(workspace)) -> Job:
    limit = services.SETTINGS.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise TooLarge(f"This file is over the {limit / 1_048_576:.0f} MB limit.")
    return await run_in_threadpool(services.upload, ws, file.filename or "part", data)


@router.post("/sample")
def upload_sample(body: SampleBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.upload_sample(ws, body.file)


@router.get("/{job_id}")
def get_job(job_id: str, ws: Workspace = Depends(workspace)) -> Job:
    return services.get_job(ws, job_id)


@router.patch("/{job_id}")
def rename(job_id: str, body: RenameBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.rename(ws, job_id, body.name, body.version)


@router.delete("/{job_id}", status_code=204)
def delete(job_id: str, ws: Workspace = Depends(workspace)) -> Response:
    services.delete_job(ws, job_id)
    return Response(status_code=204)


@router.patch("/{job_id}/settings")
def settings(job_id: str, body: SettingsPatch, ws: Workspace = Depends(workspace)) -> Job:
    return services.update_settings(ws, job_id, body.changes, body.version)


@router.patch("/{job_id}/context")
def context(job_id: str, body: ContextPatch, ws: Workspace = Depends(workspace)) -> Job:
    return services.update_context(ws, job_id, body.context, body.version)


@router.post("/{job_id}/scale")
def scale(job_id: str, body: ScaleBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.scale(ws, job_id, body.factor, body.version)


@router.post("/{job_id}/undo")
def undo(job_id: str, body: Versioned, ws: Workspace = Depends(workspace)) -> Job:
    return services.undo(ws, job_id, body.version)


class CutBody(Versioned):
    axis: Literal["x", "y", "z"]
    position_mm: float
    keep: Literal["lower", "upper", "both"]


@router.get("/{job_id}/cut")
def cut_range(job_id: str, ws: Workspace = Depends(workspace)) -> dict[str, list[float]]:
    return services.cut_range(ws, job_id)


@router.post("/{job_id}/cut")
def cut(job_id: str, body: CutBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.cut_part(ws, job_id, body.axis, body.position_mm, body.keep, body.version)


@router.post("/{job_id}/saver")
def material_saver(job_id: str, ws: Workspace = Depends(workspace)) -> Job:
    return services.material_saver(ws, job_id)


@router.post("/{job_id}/saver/apply")
def apply_material_saver(job_id: str, body: Versioned, ws: Workspace = Depends(workspace)) -> Job:
    return services.apply_material_saver(ws, job_id, body.version)


@router.post("/{job_id}/analyze")
def analyze(job_id: str, ws: Workspace = Depends(workspace)) -> Job:
    return services.analyze(ws, job_id)


@router.get("/{job_id}/orientations")
def orientations(job_id: str, ws: Workspace = Depends(workspace)) -> list[OrientationCandidate]:
    return services.orientations(ws, job_id)


@router.post("/{job_id}/recommend")
def recommend(job_id: str, ws: Workspace = Depends(workspace)) -> Job:
    return services.recommend(ws, job_id)


@router.post("/{job_id}/slice")
def slice_job(job_id: str, ws: Workspace = Depends(workspace)) -> Job:
    return services.slice_job(ws, job_id)


# ----------------------------------------------------------------- parts ---

class PartSampleBody(Versioned):
    file: str = Field(min_length=1, max_length=120)


class PartPatch(Versioned):
    name: str | None = Field(None, min_length=1, max_length=200)
    copies: int | None = Field(None, ge=1, le=50)


class MoveBody(Versioned):
    index: int = Field(ge=0, le=49, description="Which copy, from 0")
    x: float
    y: float


@router.post("/{job_id}/parts")
async def add_part(job_id: str, file: UploadFile = File(...), version: int = Form(..., ge=1),
                   ws: Workspace = Depends(workspace)) -> Job:
    limit = services.SETTINGS.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise TooLarge(f"This file is over the {limit / 1_048_576:.0f} MB limit.")
    return await run_in_threadpool(services.add_part, ws, job_id, file.filename or "part", data, version)


@router.post("/{job_id}/parts/sample")
def add_sample_part(job_id: str, body: PartSampleBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.add_sample_part(ws, job_id, body.file, body.version)


@router.patch("/{job_id}/parts/{part_id}")
def update_part(job_id: str, part_id: str, body: PartPatch, ws: Workspace = Depends(workspace)) -> Job:
    return services.update_part(ws, job_id, part_id, body.version, body.name, body.copies)


@router.delete("/{job_id}/parts/{part_id}")
def remove_part(job_id: str, part_id: str, version: int = Query(..., ge=1), ws: Workspace = Depends(workspace)) -> Job:
    return services.remove_part(ws, job_id, part_id, version)


@router.post("/{job_id}/parts/{part_id}/select")
def select_part(job_id: str, part_id: str, body: Versioned, ws: Workspace = Depends(workspace)) -> Job:
    return services.select_part(ws, job_id, part_id, body.version)


@router.post("/{job_id}/parts/{part_id}/move")
def move_copy(job_id: str, part_id: str, body: MoveBody, ws: Workspace = Depends(workspace)) -> Job:
    return services.move_copy(ws, job_id, part_id, body.index, body.x, body.y, body.version)


@router.post("/{job_id}/arrange")
def arrange(job_id: str, body: Versioned, ws: Workspace = Depends(workspace)) -> Job:
    return services.arrange_plate(ws, job_id, body.version)


@router.get("/{job_id}/parts/{part_id}/mesh")
def part_mesh(job_id: str, part_id: str, ws: Workspace = Depends(workspace)) -> Response:
    return Response(services.view_mesh(ws, job_id, part_id), media_type="application/octet-stream",
                    headers=NO_CACHE)


@router.get("/{job_id}/mesh")
def mesh(job_id: str, ws: Workspace = Depends(workspace)) -> Response:
    return Response(services.view_mesh(ws, job_id), media_type="application/octet-stream", headers=NO_CACHE)


@router.get("/{job_id}/toolpath")
def toolpath(job_id: str, ws: Workspace = Depends(workspace)) -> Response:
    return Response(services.toolpath(ws, job_id), media_type="application/octet-stream", headers=NO_CACHE)


@router.get("/{job_id}/gcode")
def gcode(job_id: str, ws: Workspace = Depends(workspace)) -> Response:
    data, name = services.gcode(ws, job_id)
    return Response(data, media_type="text/x-gcode",
                    headers={**NO_CACHE, "Content-Disposition": f'attachment; filename="{name}"'})
