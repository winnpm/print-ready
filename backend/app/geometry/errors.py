"""Errors the geometry layer raises. Each message is written for the person who uploaded the file."""
from __future__ import annotations


class GeometryError(Exception):
    """Base class. `str(error)` is safe to show to the user."""


class UnsupportedFormat(GeometryError):
    pass


class EmptyModel(GeometryError):
    pass


class CorruptFile(GeometryError):
    pass


class TooLarge(GeometryError):
    pass


class TooDetailed(TooLarge):
    """More triangles than this server checks (memory grows with the triangle count, not the file size)."""


class BadRotation(GeometryError):
    pass


class BadScale(GeometryError):
    pass
