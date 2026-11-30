// Typed client for the PrintReady API (spec 04). Adds the workspace token, turns errors into plain messages,
// and retries a change once when the job moved on since it was read (HTTP 409 on an old version).
import type {
  Job, JobSummary, MaterialProfile, OrientationCandidate, PartContext, PrinterProfile, PrintSettings, Profiles,
  Sample, WorkspaceInfo,
} from "./types";

/** Empty: the API is on the same address as the page (Next forwards /api to the backend). */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");
const TOKEN_KEY = "printready.token";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

// ------------------------------------------------------------------ token ---

let tokenPromise: Promise<string> | null = null;

function storedToken(): string | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage.getItem(TOKEN_KEY);
  } catch {
    return null; // storage blocked (private mode): the workspace lasts for this page only
  }
}

function storeToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
}

/** The workspace token, creating a workspace the first time. */
export function workspaceToken(): Promise<string> {
  if (!tokenPromise) {
    const saved = storedToken();
    tokenPromise = saved ? Promise.resolve(saved) : createWorkspace();
  }
  return tokenPromise;
}

async function createWorkspace(): Promise<string> {
  const r = await fetch(`${API_URL}/api/workspace`, { method: "POST" });
  if (!r.ok) throw await toError(r);
  const { token } = (await r.json()) as { token: string };
  storeToken(token);
  return token;
}

/** Forget the token (it was refused), so the next call makes a new workspace. */
export function resetWorkspace(): void {
  storeToken(null);
  tokenPromise = null;
}

// ---------------------------------------------------------------- request ---

async function toError(r: Response): Promise<ApiError> {
  let detail = `The server answered ${r.status}.`;
  try {
    const body = await r.json();
    if (body && typeof body.detail === "string") detail = body.detail;
  } catch {
    /* not JSON */
  }
  return new ApiError(r.status, detail);
}

type Init = Omit<RequestInit, "body"> & { json?: unknown; body?: BodyInit };

export async function request(path: string, init: Init = {}, retried = false): Promise<Response> {
  const token = await workspaceToken();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let r: Response;
  try {
    r = await fetch(`${API_URL}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, "Can't reach the PrintReady server. Check your connection and try again.");
  }
  if (r.status === 401 && !retried) {
    resetWorkspace(); // the workspace expired or was removed: start a new one
    return request(path, init, true);
  }
  if (!r.ok) throw await toError(r);
  return r;
}

async function json<T>(path: string, init: Init = {}): Promise<T> {
  return (await request(path, init)).json() as Promise<T>;
}

async function binary(path: string): Promise<ArrayBuffer> {
  return (await request(path)).arrayBuffer();
}

/**
 * Send a change based on `job.version`. When someone else changed the job first (409), reload it and send
 * the same change once more on the new version.
 */
async function versioned(job: Job, path: string, method: string, payload: Record<string, unknown>): Promise<Job> {
  try {
    return await json<Job>(path, { method, json: { ...payload, version: job.version } });
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 409 || !/changed somewhere else/.test(e.message)) throw e;
    const fresh = await getJob(job.job_id);
    return json<Job>(path, { method, json: { ...payload, version: fresh.version } });
  }
}

// -------------------------------------------------------------- endpoints ---

export const getWorkspace = () => json<WorkspaceInfo>("/api/workspace");
export const updateWorkspace = (changes: { currency?: string; prices?: Record<string, number> }) =>
  json<WorkspaceInfo>("/api/workspace", { method: "PATCH", json: changes });

export const listJobs = () => json<JobSummary[]>("/api/jobs");
export const getJob = (id: string) => json<Job>(`/api/jobs/${id}`);
export const deleteJob = async (id: string) => {
  await request(`/api/jobs/${id}`, { method: "DELETE" });
};
export const renameJob = (job: Job, name: string) => versioned(job, `/api/jobs/${job.job_id}`, "PATCH", { name });
export const updateSettings = (job: Job, changes: Partial<PrintSettings>) =>
  versioned(job, `/api/jobs/${job.job_id}/settings`, "PATCH", { changes });
export const updateContext = (job: Job, context: PartContext) =>
  versioned(job, `/api/jobs/${job.job_id}/context`, "PATCH", { context });
export const cutRange = (id: string) => json<Record<"x" | "y" | "z", [number, number]>>(`/api/jobs/${id}/cut`);
export const cutPart = (job: Job, axis: string, position_mm: number, keep: "lower" | "upper" | "both") =>
  versioned(job, `/api/jobs/${job.job_id}/cut`, "POST", { axis, position_mm, keep });
export const undoChange = (job: Job) => json<Job>(`/api/jobs/${job.job_id}/undo`, { method: "POST", json: { version: job.version } });
export const scaleJob = (job: Job, factor: number) =>
  versioned(job, `/api/jobs/${job.job_id}/scale`, "POST", { factor });

export const analyze = (id: string) => json<Job>(`/api/jobs/${id}/analyze`, { method: "POST" });
export const orientations = (id: string) => json<OrientationCandidate[]>(`/api/jobs/${id}/orientations`);
export const recommend = (id: string) => json<Job>(`/api/jobs/${id}/recommend`, { method: "POST" });
export const sliceJob = (id: string) => json<Job>(`/api/jobs/${id}/slice`, { method: "POST" });
export const findSavings = (id: string) => json<Job>(`/api/jobs/${id}/saver`, { method: "POST" });
export const applySavings = (job: Job) =>
  json<Job>(`/api/jobs/${job.job_id}/saver/apply`, { method: "POST", json: { version: job.version } });

export const meshData = (id: string) => binary(`/api/jobs/${id}/mesh`);
export const partMeshData = (id: string, partId: string) => binary(`/api/jobs/${id}/parts/${partId}/mesh`);

// ------------------------------------------------------------ the plate ---
export const addSamplePart = (job: Job, file: string) =>
  versioned(job, `/api/jobs/${job.job_id}/parts/sample`, "POST", { file });
export const updatePart = (job: Job, partId: string, changes: { name?: string; copies?: number }) =>
  versioned(job, `/api/jobs/${job.job_id}/parts/${partId}`, "PATCH", changes);
export const removePart = (job: Job, partId: string) =>
  json<Job>(`/api/jobs/${job.job_id}/parts/${partId}?version=${job.version}`, { method: "DELETE" });
export const selectPart = (job: Job, partId: string) =>
  versioned(job, `/api/jobs/${job.job_id}/parts/${partId}/select`, "POST", {});
export const moveCopy = (job: Job, partId: string, index: number, x: number, y: number) =>
  json<Job>(`/api/jobs/${job.job_id}/parts/${partId}/move`, { method: "POST", json: { version: job.version, index, x, y } });
export const arrangePlate = (job: Job) =>
  json<Job>(`/api/jobs/${job.job_id}/arrange`, { method: "POST", json: { version: job.version } });
export async function addPartFile(job: Job, file: File): Promise<Job> {
  const form = new FormData();
  form.append("file", file);
  form.append("version", String(job.version));
  return json<Job>(`/api/jobs/${job.job_id}/parts`, { method: "POST", body: form });
}
export const toolpathData = (id: string) => binary(`/api/jobs/${id}/toolpath`);
export async function gcodeUrl(id: string): Promise<string> {
  return `${API_URL}/api/jobs/${id}/gcode?token=${encodeURIComponent(await workspaceToken())}`;
}

export interface Health {
  ok: boolean; assistant: boolean; slicer: boolean; max_upload_mb: number;
  /** 0 when there is no cap */
  max_triangles: number;
}
export const getHealth = () => json<Health>("/api/health");
export const listSamples = () => json<Sample[]>("/api/samples");
export const uploadSample = (file: string) => json<Job>("/api/jobs/sample", { method: "POST", json: { file } });

export const getProfiles = () => json<Profiles>("/api/profiles");
export const addPrinter = (data: Partial<PrinterProfile>) =>
  json<PrinterProfile>("/api/profiles/printers", { method: "POST", json: data });
export const addMaterial = (data: Partial<MaterialProfile>) =>
  json<MaterialProfile>("/api/profiles/materials", { method: "POST", json: data });

/** Upload a model file, reporting progress from 0 to 1 while the bytes are sent. */
export async function uploadFile(file: File, onProgress?: (share: number) => void): Promise<Job> {
  const send = (token: string) =>
    new Promise<Job>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_URL}/api/jobs`);
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
      xhr.onerror = () => reject(new ApiError(0, "Can't reach the PrintReady server. Check your connection."));
      xhr.onload = () => {
        let detail = `The server answered ${xhr.status}.`;
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
          if (body && typeof (body as { detail?: unknown }).detail === "string") detail = (body as { detail: string }).detail;
        } catch {
          /* not JSON */
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(body as Job);
        else reject(new ApiError(xhr.status, detail));
      };
      const form = new FormData();
      form.append("file", file);
      xhr.send(form);
    });
  try {
    return await send(await workspaceToken());
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      resetWorkspace();
      return send(await workspaceToken());
    }
    throw e;
  }
}
