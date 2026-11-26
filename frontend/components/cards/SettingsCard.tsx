"use client";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { Card, StaleNote } from "@/components/Card";
import { compatibilityWarnings } from "@/lib/compat";
import { layerChoices } from "@/lib/format";
import {
  INFILL_PATTERNS, type Adhesion, type Job, type MaterialProfile, type PrinterProfile, type PrintSettings,
  type Profiles, type SupportMode,
} from "@/lib/types";

const INFILLS = [0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 80, 100];
const SUPPORTS: [SupportMode, string][] = [["off", "Off"], ["bed_only", "From the bed only"], ["everywhere", "Everywhere"]];
const ADHESION: [Adhesion, string][] = [["none", "None"], ["skirt", "Skirt"], ["brim", "Brim"], ["raft", "Raft"]];
const PATTERN_NAMES: Record<string, string> = {
  gyroid: "Gyroid", grid: "Grid", rectilinear: "Rectilinear", cubic: "Cubic", honeycomb: "Honeycomb",
  lightning: "Lightning", adaptivecubic: "Adaptive cubic",
};
const range = (a: number, b: number) => Array.from({ length: b - a + 1 }, (_, i) => a + i);

type Changes = Partial<PrintSettings>;

export function SettingsCard({ job, profiles, busy, onChange, onRecommend, onIntake, onAddPrinter, onAddMaterial }: {
  job: Job;
  profiles: Profiles | null;
  busy: boolean;
  onChange: (changes: Changes) => void;
  onRecommend: () => void;
  onIntake: () => void;
  onAddPrinter: (data: Partial<PrinterProfile>) => Promise<void>;
  onAddMaterial: (data: Partial<MaterialProfile>) => Promise<void>;
}) {
  const s = job.settings;
  const rec = job.results.recommendation;
  const printers = profiles?.printers ?? [];
  const materials = profiles?.materials ?? [];
  const printer = printers.find((p) => p.id === s.printer_id);
  const material = materials.find((m) => m.id === s.material_id);
  const fits = new Map(rec?.materials.map((f) => [f.material_id, f]) ?? []);
  const warnings = printer && material ? compatibilityWarnings(printer, material, s.nozzle_mm) : [];
  const [adding, setAdding] = useState<"printer" | "material" | null>(null);

  /** The reason for a setting, if the current value is still the one that was recommended. */
  const why = (setting: keyof PrintSettings): ReactNode => {
    const reason = rec?.reasons.find((r) => r.setting === setting);
    if (!reason || !rec) return null;
    const suggested = rec.settings[setting];
    const same = JSON.stringify(suggested) === JSON.stringify(s[setting]);
    return same ? <p className="reason">{reason.reason}</p>
      : <p className="reason changed">You changed this. Suggested: {reason.value}.</p>;
  };

  const status = !job.settings_reviewed ? "Not reviewed yet" : rec ? "Recommended, with reasons" : "Set by you";
  return (
    <Card title="How to print it" status={status}>
      {rec && job.stale.includes("recommendation") && (
        <StaleNote what="The reasons below are" why="they were worked out for earlier settings or another way up."
                   action="Recommend again" onAction={onRecommend} busy={busy} />
      )}
      <div className="row-actions">
        <button type="button" className="primary" onClick={onRecommend} disabled={busy}>
          {rec ? "Recommend again" : "Suggest settings"}
        </button>
        <button type="button" onClick={onIntake} disabled={busy}>What is it for?</button>
      </div>

      <Field label="Printer" why={null}>
        {(id) => (
          <select id={id} value={s.printer_id} disabled={busy} onChange={(e) => onChange({ printer_id: e.target.value })}>
            {printers.map((p) => (
              <option key={p.id} value={p.id}>{p.name}{p.custom ? " (custom)" : ""}</option>
            ))}
          </select>
        )}
      </Field>
      {printer && <p className="muted small">Bed {printer.build_mm.join(" × ")} mm{printer.enclosed ? ", enclosed" : ""}.</p>}
      <button type="button" className="link" onClick={() => setAdding(adding === "printer" ? null : "printer")}>
        Add my own printer
      </button>
      {adding === "printer" && <PrinterForm onSave={async (d) => { await onAddPrinter(d); setAdding(null); }} />}

      <Field label="Material" why={why("material_id")}>
        {(id) => (
          <select id={id} value={s.material_id} disabled={busy} onChange={(e) => onChange({ material_id: e.target.value })}>
            {materials.map((m) => {
              const fit = fits.get(m.id);
              return (
                <option key={m.id} value={m.id}>
                  {m.name}{m.custom ? " (custom)" : ""}{fit ? `: ${fit.verdict}` : ""}
                </option>
              );
            })}
          </select>
        )}
      </Field>
      {fits.get(s.material_id) && !why("material_id") && (
        <p className="muted small">{fits.get(s.material_id)!.reason}</p>
      )}
      {warnings.map((w) => <p key={w} className="warn-note">{w}</p>)}
      <button type="button" className="link" onClick={() => setAdding(adding === "material" ? null : "material")}>
        Add my own material
      </button>
      {adding === "material" && <MaterialForm onSave={async (d) => { await onAddMaterial(d); setAdding(null); }} />}

      <div className="grid2">
        <Field label="Nozzle" why={why("nozzle_mm")}>
          {(id) => (
            <select id={id} value={s.nozzle_mm} disabled={busy} onChange={(e) => {
              const nozzle = Number(e.target.value);
              const layers = layerChoices(nozzle);
              const layer = layers.includes(s.layer_mm) ? s.layer_mm : layers[Math.floor(layers.length / 2)];
              onChange({ nozzle_mm: nozzle, layer_mm: layer });
            }}>
              {(printer?.nozzles_mm ?? [s.nozzle_mm]).map((n) => <option key={n} value={n}>{n} mm</option>)}
            </select>
          )}
        </Field>
        <Field label="Layer height" why={why("layer_mm")}>
          {(id) => (
            <select id={id} value={s.layer_mm} disabled={busy} onChange={(e) => onChange({ layer_mm: Number(e.target.value) })}>
              {layerChoices(s.nozzle_mm).map((l) => <option key={l} value={l}>{l.toFixed(2)} mm</option>)}
            </select>
          )}
        </Field>
        <Field label="Infill" why={why("infill_percent")}>
          {(id) => (
            <select id={id} value={s.infill_percent} disabled={busy}
                    onChange={(e) => onChange({ infill_percent: Number(e.target.value) })}>
              {[...new Set([...INFILLS, s.infill_percent])].sort((a, b) => a - b)
                .map((v) => <option key={v} value={v}>{v}%</option>)}
            </select>
          )}
        </Field>
        <Field label="Infill pattern" why={why("infill_pattern")}>
          {(id) => (
            <select id={id} value={s.infill_pattern} disabled={busy}
                    onChange={(e) => onChange({ infill_pattern: e.target.value as PrintSettings["infill_pattern"] })}>
              {INFILL_PATTERNS.map((p) => <option key={p} value={p}>{PATTERN_NAMES[p] ?? p}</option>)}
            </select>
          )}
        </Field>
        <Field label="Walls" why={why("walls")}>
          {(id) => (
            <select id={id} value={s.walls} disabled={busy} onChange={(e) => onChange({ walls: Number(e.target.value) })}>
              {range(1, 10).map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          )}
        </Field>
        <Field label="Top layers" why={why("top_layers")}>
          {(id) => (
            <select id={id} value={s.top_layers} disabled={busy} onChange={(e) => onChange({ top_layers: Number(e.target.value) })}>
              {range(0, 20).map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          )}
        </Field>
        <Field label="Bottom layers" why={why("bottom_layers")}>
          {(id) => (
            <select id={id} value={s.bottom_layers} disabled={busy}
                    onChange={(e) => onChange({ bottom_layers: Number(e.target.value) })}>
              {range(0, 20).map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          )}
        </Field>
        <Field label="Supports" why={why("supports")}>
          {(id) => (
            <select id={id} value={s.supports} disabled={busy} onChange={(e) => onChange({ supports: e.target.value as SupportMode })}>
              {SUPPORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          )}
        </Field>
        <Field label="Bed adhesion" why={why("adhesion")}>
          {(id) => (
            <select id={id} value={s.adhesion} disabled={busy} onChange={(e) => onChange({ adhesion: e.target.value as Adhesion })}>
              {ADHESION.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          )}
        </Field>
      </div>
      {rec && rec.warnings && rec.warnings.length > 0 && !job.stale.includes("recommendation") &&
        rec.warnings.filter((w) => !warnings.includes(w)).map((w) => <p key={w} className="warn-note">{w}</p>)}
    </Card>
  );
}

function Field({ label, why, children }: { label: string; why: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {why}
    </div>
  );
}

function Problem({ text }: { text: string | null }) {
  return text ? <p className="warn-note" role="alert">{text}</p> : null;
}

function PrinterForm({ onSave }: { onSave: (d: Partial<PrinterProfile>) => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const num = (k: string) => Number(f.get(k));
    const data: Partial<PrinterProfile> = {
      name: String(f.get("name") ?? "").trim(),
      build_mm: [num("x"), num("y"), num("z")],
      enclosed: f.get("enclosed") === "on",
    };
    if (f.get("bed")) data.max_bed_c = num("bed");
    try {
      await onSave(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  return (
    <form className="mini-form" onSubmit={submit}>
      <label>Name <input name="name" required maxLength={60} /></label>
      <fieldset>
        <legend>Print area (mm)</legend>
        <label>Width <input name="x" type="number" min={10} max={2000} required /></label>
        <label>Depth <input name="y" type="number" min={10} max={2000} required /></label>
        <label>Height <input name="z" type="number" min={10} max={2000} required /></label>
      </fieldset>
      <label>Hottest bed (°C, optional) <input name="bed" type="number" min={0} max={200} /></label>
      <label className="check"><input name="enclosed" type="checkbox" /> It has an enclosure</label>
      <Problem text={error} />
      <button type="submit" className="primary">Add printer</button>
      <p className="muted small">Anything you leave out is copied from a generic printer, and the profile is
        labelled custom.</p>
    </form>
  );
}

function MaterialForm({ onSave }: { onSave: (d: Partial<MaterialProfile>) => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const data: Partial<MaterialProfile> = {
      name: String(f.get("name") ?? "").trim(),
      filament_type: String(f.get("type")),
    };
    for (const [key, field] of [["nozzle_c", "nozzle"], ["bed_c", "bed"], ["price_per_kg", "price"]] as const) {
      if (f.get(field)) data[key] = Number(f.get(field));
    }
    try {
      await onSave(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  return (
    <form className="mini-form" onSubmit={submit}>
      <label>Name <input name="name" required maxLength={60} placeholder="e.g. Brand X Silk PLA" /></label>
      <label>Kind
        <select name="type" defaultValue="PLA">
          <option value="PLA">PLA</option><option value="PETG">PETG</option><option value="ABS">ABS</option>
          <option value="ASA">ASA</option><option value="FLEX">Flexible (TPU)</option><option value="PA">Nylon</option>
        </select>
      </label>
      <label>Nozzle temperature (°C, optional) <input name="nozzle" type="number" min={150} max={400} /></label>
      <label>Bed temperature (°C, optional) <input name="bed" type="number" min={0} max={150} /></label>
      <label>Price per kg (optional) <input name="price" type="number" min={0} step="0.01" /></label>
      <Problem text={error} />
      <button type="submit" className="primary">Add material</button>
      <p className="muted small">Missing values come from a built-in material of the same kind, and the profile
        is labelled custom.</p>
    </form>
  );
}
