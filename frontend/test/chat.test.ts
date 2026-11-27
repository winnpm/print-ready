import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { parseSSE, sendMessage, type ChatEvent } from "@/lib/chat";

const ev = (e: object) => `event: x\ndata: ${JSON.stringify(e)}\n\n`;

describe("parseSSE", () => {
  it("splits complete events and keeps the unfinished rest", () => {
    const text = ev({ type: "text", text: "Hi" }) + ev({ type: "done", changed: false, reload: false }) + "event: te";
    const { events, rest } = parseSSE(text);
    expect(events.map((e) => e.type)).toEqual(["text", "done"]);
    expect(rest).toBe("event: te");
  });

  it("ignores a malformed event", () => {
    expect(parseSSE("data: {not json\n\n" + ev({ type: "text", text: "ok" })).events).toEqual([{ type: "text", text: "ok" }]);
  });
});

describe("sendMessage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("delivers events in order even when the network splits them anywhere", async () => {
    api.resetWorkspace();
    localStorage.setItem("printready.token", "tok");
    const whole = ev({ type: "text", text: "Making it " }) + ev({ type: "tool_start", name: "update_settings" }) +
      ev({ type: "tool_done", name: "update_settings", summary: "Changed walls to 4", is_error: false }) +
      ev({ type: "text", text: "stronger." }) + ev({ type: "done", changed: true, reload: true });
    const bytes = new TextEncoder().encode(whole);
    const cuts = [0, 5, 17, 60, 61, 130, 200, bytes.length];
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        for (let i = 0; i + 1 < cuts.length; i++) c.enqueue(bytes.slice(cuts[i], cuts[i + 1]));
        c.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status: 200 })));
    const got: ChatEvent[] = [];
    await sendMessage("j1", "make it stronger", (e) => got.push(e));
    expect(got.map((e) => e.type)).toEqual(["text", "tool_start", "tool_done", "text", "done"]);
    expect(got.filter((e) => e.type === "text").map((e) => (e as { text: string }).text).join("")).toBe("Making it stronger.");
  });

  it("throws the plain message when the assistant is off", async () => {
    localStorage.setItem("printready.token", "tok");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "The assistant is switched off on this server." }), { status: 503 })));
    await expect(sendMessage("j1", "hi", () => undefined)).rejects.toThrow("switched off");
  });
});
