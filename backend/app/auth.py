"""Who is calling: the workspace behind the bearer token, and the client address for rate limits."""
from __future__ import annotations

from fastapi import Header, HTTPException, Request

from . import services
from .db import Workspace
from .limits import TRUST_PROXY


class Unauthorized(HTTPException):
    def __init__(self, detail: str = "Open the app again to get a workspace.") -> None:
        super().__init__(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _token(request: Request, authorization: str | None) -> str | None:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            raise Unauthorized("Send the workspace token as 'Authorization: Bearer <token>'.")
        return value.strip()
    if request.method in ("GET", "HEAD"):  # file downloads opened as links
        return request.query_params.get("token") or None
    return None


def workspace(request: Request, authorization: str | None = Header(None)) -> Workspace:
    token = _token(request, authorization)
    ws = services.workspace_for_token(token) if token else None
    if ws is None:
        raise Unauthorized()
    return ws


def optional_workspace(request: Request, authorization: str | None = Header(None)) -> Workspace | None:
    try:
        return workspace(request, authorization)
    except Unauthorized:
        return None


def client_address(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # The last entry is the one our proxy wrote; earlier ones come from the client and can be made up.
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"
