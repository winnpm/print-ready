"use client";
// Page state and data flow: the parts list, the current part, the viewer, and the cards.
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";

import { EstimateCard } from "@/components/cards/EstimateCard";
import { ChatPanel } from "@/components/chat/ChatPanel";
import { CutPanel, type CutPlane } from "@/components/CutPanel";
import { OrientationCard } from "@/components/cards/OrientationCard";
import { SaverCard } from "@/components/cards/SaverCard";
import { RisksCard } from "@/components/cards/RisksCard";
import { SettingsCard } from "@/components/cards/SettingsCard";
import { DropZone } from "@/components/DropZone";
import { IntakePanel } from "@/components/IntakePanel";
import { PartsList } from "@/components/PartsList";
import { PlateBar } from "@/components/PlateBar";
import { KindLegend, LayerSlider } from "@/components/viewer/PreviewControls";
import type { ViewMode, ViewPart } from "@/components/viewer/Viewer";
import * as api from "@/lib/api";
import { size as fmtSize } from "@/lib/format";
import { decodeMesh, type ViewMesh } from "@/lib/mesh";
import { plateWords } from "@/lib/plate";
import { decodeToolpath, type DecodedToolpath } from "@/lib/toolpath";
import type {
  Job, JobSummary, MaterialProfile, OrientationCandidate, PartContext, PrinterProfile, PrintSettings, Profiles, Sample,
  Vec3,
} from "@/lib/types";

const Viewer = dynamic(() => import("@/components/viewer/Viewer"), {
  ssr: false,
  loading: () => <div className="viewer-canvas loading">Loading the 3D view…</div>,
});

const MODES: [ViewMode, string][] = [["solid", "Solid"], ["see_through", "See-through"], ["preview", "Print preview"]];

export default function Workspace() {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [meshes, setMeshes] = useState<Map<string, ViewMesh>>(new Map());
  const [moveMode, setMoveMode] = useState(false);
  const [profiles, setProfiles] = useState<Profiles | null>(null);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [limits, setLimits] = useState<{ mb: number; triangles: number } | null>(null);
  const [orient, setOrient] = useState<OrientationCandidate[] | null>(null);
  const [toolpath, setToolpath] = useState<{ hash: string; data: DecodedToolpath } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [mode, setMode] = useState<ViewMode>("solid");
  const [layer, setLayer] = useState(0);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [intake, setIntake] = useState(false);
  const [fit, setFit] = useState(0);
  const [gcodeHref, setGcodeHref] = useState<string | null>(null);
  const [cutOpen, setCutOpen] = useState(false);
  const [cutPlane, setCutPlane] = useState<CutPlane | null>(null);

  /** Run a step that talks to the server, showing what it is doing and any error in plain words. */
  const run = useCallback(async (label: string, step: () => Promise<void>) => {
    setBusy(label);
    setError(null);
    try {
      await step();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (e instanceof api.ApiError && e.status === 404) api.listJobs().then(setJobs).catch(() => undefined);
    } finally {
      setBusy(null);
      setProgress(null);
    }
  }, []);

  const refreshList = useCallback(() => api.listJobs().then(setJobs).catch(() => undefined), []);
  const applyJob = useCallback((j: Job) => {
    setJob(j);
    void refreshList();
  }, [refreshList]);

  // ---------------------------------------------------------- first load ---
  useEffect(() => {
    void run("Opening your workspace…", async () => {
      const [list, prof, smp] = await Promise.all([api.listJobs(), api.getProfiles(), api.listSamples()]);
      setJobs(list);
      setProfiles(prof);
      setSamples(smp);
    });
    api.getHealth().then((h) => setLimits({ mb: h.max_upload_mb, triangles: h.max_triangles })).catch(() => undefined);
  }, [run]);

  // Escape clears the selected risk.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setSelected(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const undoLast = useCallback(() => {
    if (!job?.undo_label || busy) return;
    const label = job.undo_label;
    void run(`Undoing ${label}…`, async () => {
      applyJob(await api.undoChange(job));
      setFit((n) => n + 1);
    });
  }, [job, busy, run, applyJob]);

  // Ctrl/Cmd+Z undoes, except while typing in a text box.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && !typing) {
        e.preventDefault();
        undoLast();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undoLast]);

  // The viewer meshes, one per part: load again only when a part's geometry changes (for example after scaling).
  const meshKeys = useMemo(() => (job ? job.parts.map((p) => `${job.job_id}:${p.part_id}:${p.model_key}`) : []), [job]);
  useEffect(() => {
    if (!job) return;
    const missing = job.parts.filter((p) => !meshes.has(`${job.job_id}:${p.part_id}:${p.model_key}`));
    const wanted = new Set(meshKeys);
    if ([...meshes.keys()].some((k) => !wanted.has(k))) {
      setMeshes((old) => new Map([...old].filter(([k]) => wanted.has(k))));
    }
    if (!missing.length) return;
    let gone = false;
    Promise.all(missing.map(async (p) => [`${job.job_id}:${p.part_id}:${p.model_key}`,
                                           decodeMesh(await api.partMeshData(job.job_id, p.part_id))] as const))
      .then((loaded) => { if (!gone) setMeshes((old) => new Map([...old, ...loaded])); })
      .catch((e) => !gone && setError(e instanceof Error ? e.message : String(e)));
    return () => { gone = true; };
  }, [job, meshKeys, meshes]);
  const viewParts: ViewPart[] = useMemo(() => (job ? job.parts.map((p) => ({
    part: p, mesh: meshes.get(`${job.job_id}:${p.part_id}:${p.model_key}`) ?? null,
  })) : []), [job, meshes]);

  // The print preview: load when a fresh slice exists.
  const tpHash = job && !job.stale.includes("toolpath") ? job.results.toolpath_hash : "";
  useEffect(() => {
    if (!job || !tpHash) { setToolpath(null); return; }
    if (toolpath?.hash === `${job.job_id}:${tpHash}`) return;
    let gone = false;
    api.toolpathData(job.job_id).then((buf) => {
      if (gone) return;
      const data = decodeToolpath(buf);
      setToolpath({ hash: `${job.job_id}:${tpHash}`, data });
      setLayer(Math.max(0, data.header.layers.z.length - 1));
    }).catch((e) => {
      if (gone) return;
      setToolpath(null);
      setMode((m) => (m === "preview" ? "solid" : m));
      setError(`Couldn't load the print preview: ${e instanceof Error ? e.message : String(e)}`);
    });
    return () => { gone = true; };
  }, [job, tpHash, toolpath?.hash]);
  // Leave the preview only when there is no fresh slice. While its toolpath is still downloading, stay and say so.
  useEffect(() => { if (mode === "preview" && !tpHash) setMode("solid"); }, [mode, tpHash]);

  useEffect(() => {
    if (!job?.results.estimate?.gcode_available) { setGcodeHref(null); return; }
    api.gcodeUrl(job.job_id).then(setGcodeHref).catch(() => setGcodeHref(null));
  }, [job?.job_id, job?.results.estimate?.gcode_available, job?.results.estimate?.settings_hash]);

  // ------------------------------------------------------------- actions ---
  const show = (j: Job) => {
    setJob(j);
    setCutOpen(false);
    setSelected(null);
    setMode("solid");
    setOrient(null);
    setHidden(new Set());
    setMoveMode(false);
    setFit((n) => n + 1);
  };

  const open = (id: string) => run("Opening the part…", async () => {
    show(await api.getJob(id));
    setIntake(false);
  });

  const uploaded = (j: Job) => {
    show(j);
    setIntake(true);
    void refreshList();
  };

  const onFile = (file: File) => run("Uploading…", async () => {
    const j = await api.uploadFile(file, (share) => {
      setProgress(share);
      if (share >= 1) { setProgress(null); setBusy("Reading and repairing the mesh, then checking it for problems…"); }
    });
    uploaded(j);
  });

  const onSample = (file: string) => run("Loading the sample and checking it…", async () => uploaded(await api.uploadSample(file)));

  /** Change settings, then check the risks again for the new settings (slicing waits until asked). */
  const changeSettings = (changes: Partial<PrintSettings>) => job && run("Saving and checking again…", async () => {
    let j = await api.updateSettings(job, changes);
    setJob(j);
    if (j.stale.includes("risks")) j = await api.analyze(j.job_id);
    applyJob(j);
  });

  const recheck = () => job && run("Checking for problems…", async () => applyJob(await api.analyze(job.job_id)));
  const scale = (factor: number) => job && run("Scaling and checking again…", async () => {
    applyJob(await api.scaleJob(job, factor));
    setFit((n) => n + 1);
  });

  const recommend = (context?: PartContext) => job && run("Working out the settings…", async () => {
    let j = job;
    if (context) j = await api.updateContext(j, context);
    applyJob(await api.recommend(j.job_id));
    setIntake(false);
  });

  // Finding orientations saves them with the part (a new version), so reload the part afterwards.
  const loadOrientations = async (id: string) => {
    setOrient(await api.orientations(id));
    setJob(await api.getJob(id));
  };
  const findOrientations = () => job && run("Trying orientations…", () => loadOrientations(job.job_id));
  const useOrientation = (c: OrientationCandidate) => job && run("Turning the part and checking again…", async () => {
    let j = await api.updateSettings(job, { rotation: c.rotation });
    j = await api.analyze(j.job_id);
    applyJob(j);
    await loadOrientations(j.job_id);
    setSelected(null);
    setFit((n) => n + 1);
  });

  const slice = () => job && run("Slicing with PrusaSlicer…", async () => applyJob(await api.sliceJob(job.job_id)));

  const addPrinter = async (data: Partial<PrinterProfile>) => {
    const p = await api.addPrinter(data);
    setProfiles(await api.getProfiles());
    changeSettings({ printer_id: p.id });
  };
  const addMaterial = async (data: Partial<MaterialProfile>) => {
    const m = await api.addMaterial(data);
    setProfiles(await api.getProfiles());
    changeSettings({ material_id: m.id });
  };

  const rename = (id: string, name: string) => run("Renaming…", async () => {
    const j = id === job?.job_id ? job : await api.getJob(id);
    const renamed = await api.renameJob(j, name);
    if (id === job?.job_id) setJob(renamed);
    await refreshList();
  });
  const remove = (id: string) => run("Deleting…", async () => {
    await api.deleteJob(id);
    if (id === job?.job_id) { setJob(null); setToolpath(null); }
    await refreshList();
  });
  const newPart = () => { setJob(null); setToolpath(null); setIntake(false); setError(null); };

  // ------------------------------------------------------------ the plate ---
  /** A plate change: the part the cards act on may change, so drop what was shown for the old one. */
  const plateChange = (label: string, step: () => Promise<Job>) => job && run(label, async () => {
    const before = job.selected;
    const j = await step();
    applyJob(j);
    if (j.selected !== before) { setOrient(null); setSelected(null); }
  });
  const selectPart = (partId: string) => job && partId !== job.selected &&
    plateChange("Selecting the part…", () => api.selectPart(job, partId));
  const moveCopy = (partId: string, index: number, x: number, y: number) =>
    job ? run("Moving the copy and checking the plate…", async () => applyJob(await api.moveCopy(job, partId, index, x, y)))
        : undefined;
  const plate = job && (
    <PlateBar job={job} samples={samples} busy={!!busy} moveMode={moveMode} onMoveMode={setMoveMode}
              onSelect={selectPart}
              onCopies={(pid, n) => plateChange("Arranging the copies and checking the plate…", () => api.updatePart(job, pid, { copies: n }))}
              onRename={(pid, name) => plateChange("Renaming…", () => api.updatePart(job, pid, { name }))}
              onRemove={(pid) => plateChange("Removing the part…", () => api.removePart(job, pid))}
              onAddFile={(f) => plateChange("Adding the part and checking it…", () => api.addPartFile(job, f))}
              onAddSample={(f) => plateChange("Adding the sample and checking it…", () => api.addSamplePart(job, f))}
              onArrange={() => plateChange("Arranging the plate…", () => api.arrangePlate(job))}
              onNudge={(pid, k, dx, dy) => {
                const at = job.parts.find((p) => p.part_id === pid)?.positions[k];
                if (at) void moveCopy(pid, k, at[0] + dx, at[1] + dy);
              }} />
  );

  // ------------------------------------------------------------- derived ---
  const risks = useMemo(() => job?.results.risks?.risks ?? [], [job]);
  const selectedRisk = risks.find((r) => r.id === selected) ?? null;
  const printer = profiles?.printers.find((p) => p.id === job?.settings.printer_id);
  const bed: Vec3 = printer?.build_mm ?? [220, 220, 250];
  const label = job
    ? `3D view of ${job.name} (${plateWords(job)}), on the ${printer?.name ?? "printer"} bed. ` +
      `${risks.length} problems coloured on the ${job.parts.length > 1 ? "parts" : "part"}.`
    : "3D view";

  return (
    <div className="app">
      <header className="topbar">
        <span className="logo">
          <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 6c-1-2.5 0-4 2-4.5" stroke="#6fdc8c" strokeWidth="2" fill="none" strokeLinecap="round" />
            <ellipse cx="12" cy="14" rx="10" ry="8" fill="#ff8a1f" />
            <path d="M7 12l2.2-2.6L11 12zM13 12l1.8-2.6L17 12zM7.5 16.5q4.5 3 9 0l-1.5.4-1.2-.9-1.2.9h-1.2l-1.2-.9-1.2.9z"
                  fill="#1a0f00" />
          </svg>
          PrintReady
        </span>
        <span className="tagline">Will your 3D model print? Find out before you waste plastic.</span>
        <span className="status-line" aria-live="polite">{busy && job ? busy : ""}</span>
      </header>
      {error && job && (
        <div className="error-bar" role="alert">
          <span>{error}</span>
          <button type="button" className="link" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}
      <div className="layout">
        <PartsList jobs={jobs} currentId={job?.job_id ?? null} onOpen={open} onNew={newPart}
                   onRename={rename} onDelete={remove} />
        <main className="centre">
          {!job ? (
            <DropZone samples={samples} maxMb={limits?.mb ?? null} maxTriangles={limits?.triangles} busy={busy} progress={progress} error={error} onFile={onFile} onSample={onSample} />
          ) : (
            <>
              <div className="viewer-bar">
                <h1 className="part-title">{job.name}</h1>
                <span className="muted small">
                  {job.parts.length > 1 || job.parts[0].copies > 1 ? plateWords(job) : fmtSize(job.stats.size)}
                </span>
                <div className="modes" role="group" aria-label="View">
                  {MODES.map(([m, l]) => (
                    <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
                            disabled={m === "preview" && !tpHash}
                            title={m === "preview" && !tpHash ? "Slice the part first" : undefined}>{l}</button>
                  ))}
                </div>
                <button type="button" onClick={() => setFit((n) => n + 1)}>Fit to view</button>
                <button type="button" aria-pressed={cutOpen} onClick={() => { setCutOpen(!cutOpen); setMode("solid"); }}>
                  ✂ Cut
                </button>
                <button type="button" onClick={undoLast} disabled={!job.undo_label || !!busy}
                        title={job.undo_label ? `Undo: ${job.undo_label} (Ctrl+Z)` : "Nothing to undo"}
                        aria-label={job.undo_label ? `Undo: ${job.undo_label}` : "Undo (nothing to undo)"}>
                  ↶ Undo{job.undo_label ? `: ${job.undo_label.length > 28 ? `${job.undo_label.slice(0, 27)}…` : job.undo_label}` : ""}
                </button>
              </div>
              {plate}
              <Viewer parts={viewParts} selectedPart={job.selected} moveMode={moveMode} onMove={moveCopy}
                      onPick={(pid) => { if (!moveMode) void selectPart(pid); }} bed={bed}
                      risks={risks} selectedRisk={selectedRisk} mode={mode} toolpath={toolpath?.data ?? null}
                      layer={layer} hiddenKinds={hidden} fitSignal={fit} label={label}
                      cutPlane={cutOpen && mode !== "preview" ? cutPlane : null} />
              {cutOpen && (
                <CutPanel job={job} busy={!!busy} onPlane={setCutPlane} onClose={() => setCutOpen(false)}
                          onCut={(plane, keep) => run("Cutting the part and checking again…", async () => {
                            const j = await api.cutPart(job, plane.axis, plane.position, keep);
                            applyJob(j);
                            if (j.selected !== job.selected) setOrient(null);
                            setSelected(null);
                            setFit((n) => n + 1);
                          })} />
              )}
              {mode === "preview" && !toolpath && (
                <p className="muted small" role="status">Loading the print preview…</p>
              )}
              {mode === "preview" && toolpath && (
                <div className="preview-controls">
                  <LayerSlider toolpath={toolpath.data} layer={layer} onLayer={setLayer} />
                  <KindLegend toolpath={toolpath.data} hidden={hidden} onToggle={(k) => {
                    const next = new Set(hidden);
                    if (next.has(k)) next.delete(k); else next.add(k);
                    setHidden(next);
                  }} />
                </div>
              )}
              {mode !== "preview" && risks.length > 0 && !selectedRisk && (
                <p className="muted small">Coloured faces have a problem. Select a problem in the list to turn the
                  view to it (overhangs are underneath, so the view turns to look up at them).</p>
              )}
              {!job.repair.watertight && (
                <p className="warn-note">The model has holes that repair could not close. Results may be incomplete.</p>
              )}
              <ChatPanel jobId={job.job_id} onChanged={() => {
                void api.getJob(job.job_id).then((j) => { setJob(j); void refreshList(); }).catch(() => undefined);
              }} />
            </>
          )}
        </main>
        <aside className="cards" aria-label="Checks and settings">
          {job && intake && (
            <IntakePanel initial={job.context} busy={!!busy} onSubmit={(c) => recommend(c)} onSkip={() => setIntake(false)} />
          )}
          {job && (
            <>
              <RisksCard job={job} selectedId={selected} onSelect={setSelected} onRecheck={recheck} onScale={scale}
                         busy={!!busy} />
              <OrientationCard candidates={orient} stale={job.stale.includes("orientations")} busy={!!busy}
                               onFind={findOrientations} onUse={useOrientation} />
              <SettingsCard job={job} profiles={profiles} busy={!!busy} onChange={changeSettings}
                            onRecommend={() => recommend()} onIntake={() => setIntake(true)}
                            onAddPrinter={addPrinter} onAddMaterial={addMaterial} />
              <SaverCard job={job} busy={!!busy}
                         onFind={() => run("Trying lighter settings and slicing both…", async () => applyJob(await api.findSavings(job.job_id)))}
                         onApply={() => run("Applying the lighter settings…", async () => applyJob(await api.applySavings(job)))} />
              <EstimateCard job={job} busy={busy === "Slicing with PrusaSlicer…"} gcodeHref={gcodeHref} onSlice={slice}
                            onPreview={() => setMode("preview")} />
            </>
          )}
          {!job && (
            <div className="how">
              <h2>How it works</h2>
              <ol>
                <li>Drop in your model.</li>
                <li>See every likely problem, marked on the part, with what to do about it.</li>
                <li>Get settings for your printer and material, each with the reason.</li>
                <li>Slice it to get the real time and plastic, and preview it layer by layer.</li>
              </ol>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
