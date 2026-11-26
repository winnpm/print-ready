"""Workspaces and profiles."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import services
from ..auth import client_address, optional_workspace, workspace
from ..db import Workspace

router = APIRouter(prefix="/api")


class WorkspaceUpdate(BaseModel):
    currency: str | None = Field(None, max_length=8)
    prices: dict[str, float] | None = None


def _ws_out(ws: Workspace) -> dict[str, Any]:
    return {"workspace_id": ws.id, "currency": ws.currency, "prices": ws.prices}


@router.post("/workspace")
def create_workspace(request: Request) -> dict[str, Any]:
    ws, token = services.create_workspace(client_address(request))
    return {"token": token, **_ws_out(ws)}


@router.get("/workspace")
def get_workspace(ws: Workspace = Depends(workspace)) -> dict[str, Any]:
    return _ws_out(ws)


@router.patch("/workspace")
def update_workspace(body: WorkspaceUpdate, ws: Workspace = Depends(workspace)) -> dict[str, Any]:
    return _ws_out(services.update_workspace(ws, body.currency, body.prices))


@router.get("/samples")
def samples() -> list[dict[str, str]]:
    return services.list_samples()


@router.get("/profiles")
def profiles(ws: Workspace | None = Depends(optional_workspace)) -> dict[str, Any]:
    return services.list_profiles(ws)


@router.post("/profiles/printers")
def add_printer(body: dict[str, Any], ws: Workspace = Depends(workspace)):
    return services.add_printer(ws, body)


@router.post("/profiles/materials")
def add_material(body: dict[str, Any], ws: Workspace = Depends(workspace)):
    return services.add_material(ws, body)
