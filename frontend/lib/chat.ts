// The assistant's API: history, clearing, and a turn read as Server-Sent Events from a POST.
import { request } from "./api";

export interface ToolLine {
  name: string;
  summary: string;
  is_error: boolean;
}

export interface ChatEntry {
  role: "user" | "assistant";
  text: string;
  tools: ToolLine[];
  error: string | null;
  at: number;
}

export type ChatEvent =
  | { type: "text"; text: string }
  | { type: "tool_start"; name: string }
  | ({ type: "tool_done" } & ToolLine)
  | { type: "done"; changed: boolean; reload: boolean }
  | { type: "error"; message: string; reload: boolean };

export const MAX_MESSAGE = 2000;

/** Split a buffer of SSE text into complete events and the unfinished rest. */
export function parseSSE(buffer: string): { events: ChatEvent[]; rest: string } {
  const events: ChatEvent[] = [];
  const parts = buffer.replace(/\r\n/g, "\n").split("\n\n");
  const rest = parts.pop() ?? "";
  for (const part of parts) {
    const data = part.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
    if (!data) continue;
    try {
      events.push(JSON.parse(data) as ChatEvent);
    } catch {
      /* ignore a malformed event */
    }
  }
  return { events, rest };
}

export async function getChat(jobId: string): Promise<{ entries: ChatEntry[]; enabled: boolean }> {
  return (await request(`/api/jobs/${jobId}/chat`)).json();
}

export async function clearChat(jobId: string): Promise<void> {
  await request(`/api/jobs/${jobId}/chat`, { method: "DELETE" });
}

/** Send a message and call `onEvent` for each event as it arrives. Errors before streaming throw ApiError. */
export async function sendMessage(jobId: string, message: string, onEvent: (e: ChatEvent) => void): Promise<void> {
  const r = await request(`/api/jobs/${jobId}/chat`, { method: "POST", json: { message } });
  if (!r.body) throw new Error("The assistant sent no reply.");
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: true });
    const { events, rest } = parseSSE(done ? `${buffer}\n\n` : buffer);
    buffer = rest;
    events.forEach(onEvent);
    if (done) break;
  }
}
