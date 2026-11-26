import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import type { Job } from "@/lib/types";

type Call = { url: string; init?: RequestInit };

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("api client", () => {
  let calls: Call[];
  let queue: Response[];

  beforeEach(() => {
    localStorage.clear();
    api.resetWorkspace();
    calls = [];
    queue = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const next = queue.shift();
      if (!next) throw new Error(`unexpected request to ${url}`);
      return next;
    }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("creates a workspace once and sends its token", async () => {
    queue.push(reply(200, { token: "tok-1" }), reply(200, []), reply(200, []));
    await api.listJobs();
    await api.listJobs();
    expect(calls.map((c) => c.url)).toEqual(["/api/workspace", "/api/jobs", "/api/jobs"]);
    expect(new Headers(calls[1].init?.headers).get("Authorization")).toBe("Bearer tok-1");
    expect(localStorage.getItem("printready.token")).toBe("tok-1");
  });

  it("shows the server's plain message", async () => {
    localStorage.setItem("printready.token", "tok");
    queue.push(reply(400, { detail: "'dwg' files are not supported. Use STL, 3MF, OBJ or STEP (.step, .stp)." }));
    await expect(api.getJob("abc")).rejects.toThrow("Use STL, 3MF, OBJ or STEP");
  });

  it("starts a new workspace when the old token is refused", async () => {
    localStorage.setItem("printready.token", "expired");
    queue.push(reply(401, { detail: "Open the app again to get a workspace." }), reply(200, { token: "fresh" }), reply(200, []));
    expect(await api.listJobs()).toEqual([]);
    expect(new Headers(calls[2].init?.headers).get("Authorization")).toBe("Bearer fresh");
  });

  it("retries a change once on the newest version after a 409", async () => {
    localStorage.setItem("printready.token", "tok");
    const job = { job_id: "j1", version: 3 } as Job;
    queue.push(
      reply(409, { detail: "This part was changed somewhere else. Reload it and try again." }),
      reply(200, { job_id: "j1", version: 5 }),
      reply(200, { job_id: "j1", version: 6 }),
    );
    const out = await api.updateSettings(job, { walls: 4 });
    expect(out.version).toBe(6);
    const bodies = calls.filter((c) => c.init?.method === "PATCH").map((c) => JSON.parse(String(c.init?.body)));
    expect(bodies).toEqual([{ changes: { walls: 4 }, version: 3 }, { changes: { walls: 4 }, version: 5 }]);
  });

  it("does not retry other conflicts", async () => {
    localStorage.setItem("printready.token", "tok");
    queue.push(reply(409, { detail: "This part is already being sliced. Wait for it to finish." }));
    await expect(api.updateSettings({ job_id: "j1", version: 1 } as Job, { walls: 2 })).rejects.toThrow("already being sliced");
    expect(calls).toHaveLength(1);
  });

  it("reports an unreachable server in words", async () => {
    localStorage.setItem("printready.token", "tok");
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(api.listJobs()).rejects.toThrow("Can't reach the PrintReady server");
  });
});
