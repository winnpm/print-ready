"""The Job: one uploaded part with its settings, context and results. Part of the API contract."""
from __future__ import annotations

import time

from pydantic import BaseModel, Field, computed_field

from .schemas import (Estimate, MeshStats, OrientationCandidate, PartContext, PrintSettings, Recommendation,
                      RepairReport, RiskReport, Severity, UnitsGuess)


class SaverChange(BaseModel):
    setting: str
    value: str | int | float
    reason: str


class Savings(BaseModel):
    settings_hash: str = Field(description="The settings it was worked out from")
    proposed_hash: str = Field(description="The settings hash once the proposal is applied")
    changes: list[SaverChange]
    dropped: list[str] = Field(default_factory=list, description="Changes left out because they added a risk")
    current: Estimate
    proposed: Estimate | None = None
    saved_g: float = 0.0
    saved_share: float = 0.0
    saved_s: float = 0.0
    saved_cost: float = 0.0
    lean: bool = Field(description="Less than 3% to save: the settings are already lean")


class Results(BaseModel):
    risks: RiskReport | None = None
    orientations: list[OrientationCandidate] | None = None
    orientations_key: str = Field("", description="Orientations depend on printer, material and mesh, not rotation")
    recommendation: Recommendation | None = None
    recommendation_hash: str = Field("", description="Settings hash right after the recommendation was applied")
    estimate: Estimate | None = None
    toolpath_hash: str = ""
    saver: Savings | None = None


class UndoEntry(BaseModel):
    n: int = Field(description="Sequence number; mesh backups live in undo/<n>/")
    label: str = Field(description="What the change did, e.g. 'infill 40%'")
    state: dict = Field(description="The job's setup fields before the change")
    meshes: list[str] = Field(default_factory=list, description="Parts whose mesh was backed up before the change")


class Readiness(BaseModel):
    model_ok: bool
    risks_checked: bool
    critical: int
    warnings: int
    settings_reviewed: bool
    estimate_fresh: bool
    ready: bool


class Job(BaseModel):
    job_id: str
    workspace_id: str
    name: str
    filename: str
    source_format: str
    created: float = Field(default_factory=time.time)
    updated: float = Field(default_factory=time.time)
    version: int = 0
    stats: MeshStats
    units: UnitsGuess
    repair: RepairReport
    model_key: str = Field(description="SHA-256 of the stored mesh")
    view_simplified: bool = False
    settings: PrintSettings = Field(default_factory=PrintSettings)
    settings_hash: str = ""
    orientation_key: str = ""
    context: PartContext = Field(default_factory=PartContext)
    settings_reviewed: bool = False
    material_chosen: bool = Field(False, description="The user picked the material; the recommender keeps it")
    results: Results = Field(default_factory=Results)
    undo: list[UndoEntry] = Field(default_factory=list, description="Newest last")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def undo_label(self) -> str | None:
        """What the next undo takes back, or None when there is nothing to undo."""
        return self.undo[-1].label if self.undo else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def stale(self) -> list[str]:
        """Results computed for other settings (kept, but not current)."""
        r = self.results
        out = []
        if r.risks is not None and r.risks.settings_hash != self.settings_hash:
            out.append("risks")
        if r.orientations is not None and r.orientations_key != self.orientation_key:
            out.append("orientations")
        if r.recommendation is not None and r.recommendation_hash != self.settings_hash:
            out.append("recommendation")
        if r.estimate is not None and r.estimate.settings_hash != self.settings_hash:
            out.append("estimate")
        if r.toolpath_hash and r.toolpath_hash != self.settings_hash:
            out.append("toolpath")
        if r.saver is not None and r.saver.settings_hash != self.settings_hash:
            out.append("saver")
        return out

    @computed_field  # type: ignore[prop-decorator]
    @property
    def readiness(self) -> Readiness:
        stale = set(self.stale)
        risks = self.results.risks
        checked = risks is not None and "risks" not in stale
        critical = sum(1 for x in risks.risks if x.severity == Severity.critical) if checked else 0
        warnings = sum(1 for x in risks.risks if x.severity == Severity.warning) if checked else 0
        fresh = self.results.estimate is not None and "estimate" not in stale
        model_ok = self.repair.watertight
        return Readiness(model_ok=model_ok, risks_checked=checked, critical=critical, warnings=warnings,
                         settings_reviewed=self.settings_reviewed, estimate_fresh=fresh,
                         ready=model_ok and checked and critical == 0 and fresh)

    def summary(self) -> dict:
        """The row shown in the parts list."""
        r = self.readiness
        worst = "critical" if r.critical else "warning" if r.warnings else "ok" if r.risks_checked else "unchecked"
        return {"filename": self.filename, "size": list(self.stats.size), "worst": worst, "ready": r.ready}
