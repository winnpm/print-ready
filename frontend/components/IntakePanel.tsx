"use client";
// After an upload: three short questions about the part, each skippable. The answers become the job's
// context, and the settings are recommended from them.
import { useState } from "react";

import type { Environment, PartContext, Priority, Use } from "@/lib/types";

const USES: [Use, string, string][] = [
  ["decorative", "Decoration", "It only has to look right"],
  ["everyday", "Everyday use", "It gets handled or knocked about"],
  ["load_bearing", "Carries weight", "A bracket, hook or mount"],
];
const PLACES: [Environment, string][] = [["indoors", "Indoors"], ["outdoors", "Outdoors"], ["hot", "Somewhere hot (a car, near a heater)"]];
const PRIORITIES: [Priority, string][] = [
  ["speed", "Speed"], ["strength", "Strength"], ["looks", "Looks"], ["save_material", "Saving plastic"],
];

export function IntakePanel({ initial, busy, onSubmit, onSkip }: {
  initial: PartContext;
  busy: boolean;
  onSubmit: (context: PartContext) => void;
  onSkip: () => void;
}) {
  const [use, setUse] = useState<Use | null>(initial.use ?? null);
  const [place, setPlace] = useState<Environment | null>(initial.environment ?? null);
  const [priorities, setPriorities] = useState<Priority[]>(initial.priorities ?? []);
  const [flexible, setFlexible] = useState<boolean>(initial.flexible ?? false);
  const toggle = (p: Priority) => setPriorities(priorities.includes(p) ? priorities.filter((x) => x !== p) : [...priorities, p]);

  return (
    <section className="intake" aria-labelledby="intake-h">
      <h2 id="intake-h">What is this part for?</h2>
      <p className="muted">Answer what you know. PrintReady uses it to pick the material and settings.</p>
      <fieldset>
        <legend>What it does</legend>
        {USES.map(([v, label, hint]) => (
          <label key={v} className="choice">
            <input type="radio" name="use" checked={use === v} onChange={() => setUse(v)} />
            <span><strong>{label}</strong> <span className="muted">{hint}</span></span>
          </label>
        ))}
        <label className="choice">
          <input type="radio" name="use" checked={use === null} onChange={() => setUse(null)} />
          <span className="muted">Skip</span>
        </label>
      </fieldset>
      <fieldset>
        <legend>Where it will be used</legend>
        {PLACES.map(([v, label]) => (
          <label key={v} className="choice">
            <input type="radio" name="place" checked={place === v} onChange={() => setPlace(v)} />
            <span>{label}</span>
          </label>
        ))}
        <label className="choice">
          <input type="radio" name="place" checked={place === null} onChange={() => setPlace(null)} />
          <span className="muted">Skip</span>
        </label>
      </fieldset>
      <fieldset>
        <legend>What matters most (any number)</legend>
        {PRIORITIES.map(([v, label]) => (
          <label key={v} className="choice">
            <input type="checkbox" checked={priorities.includes(v)} onChange={() => toggle(v)} />
            <span>{label}</span>
          </label>
        ))}
        <label className="choice">
          <input type="checkbox" checked={flexible} onChange={(e) => setFlexible(e.target.checked)} />
          <span>It has to bend (a phone case, a gasket)</span>
        </label>
      </fieldset>
      <div className="row-actions">
        <button type="button" className="primary" disabled={busy}
                onClick={() => onSubmit({ use, environment: place, priorities, flexible })}>
          {busy ? "Working out settings…" : "Recommend settings"}
        </button>
        <button type="button" onClick={onSkip} disabled={busy}>Skip for now</button>
      </div>
    </section>
  );
}
