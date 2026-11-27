"use client";
// The assistant, under the viewer: the conversation about this part, what it changed, and a message box.
import { Fragment, useEffect, useId, useRef, useState, type ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { clearChat, getChat, MAX_MESSAGE, sendMessage, type ChatEntry, type ToolLine } from "@/lib/chat";

const SUGGESTIONS = [
  "Why does it need supports?",
  "It holds a shelf. Make it strong enough.",
  "Make it print faster.",
  "How long will it take, and how much plastic?",
];

/** Plain text with **bold** and line breaks; nothing else is interpreted. */
function Rich({ text }: { text: string }) {
  return (
    <>
      {text.split("\n").map((line, i) => (
        <Fragment key={i}>
          {i > 0 && <br />}
          {line.split(/(\*\*[^*]+\*\*)/g).map((bit, j) =>
            bit.startsWith("**") && bit.endsWith("**") && bit.length > 4
              ? <strong key={j}>{bit.slice(2, -2)}</strong> : <Fragment key={j}>{bit}</Fragment>)}
        </Fragment>
      ))}
    </>
  );
}

function Tools({ tools }: { tools: ToolLine[] }) {
  if (!tools.length) return null;
  return (
    <ul className="chat-tools">
      {tools.map((t, i) => (
        <li key={i} className={t.is_error ? "bad" : undefined}>
          <span aria-hidden="true">{t.is_error ? "✕" : "✓"}</span> {t.summary}
        </li>
      ))}
    </ul>
  );
}

function Bubble({ entry, live }: { entry: ChatEntry; live?: ReactNode }) {
  return (
    <li className={`chat-msg ${entry.role}`}>
      <span className="sr-only">{entry.role === "user" ? "You said:" : "Assistant:"}</span>
      {entry.role === "assistant" && <Tools tools={entry.tools} />}
      {entry.text && <div className="chat-text"><Rich text={entry.text} /></div>}
      {live}
      {entry.error && <p className="warn-note">{entry.error}</p>}
    </li>
  );
}

export function ChatPanel({ jobId, onChanged }: { jobId: string; onChanged: () => void }) {
  const [entries, setEntries] = useState<ChatEntry[]>([]);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [draft, setDraft] = useState("");
  const [live, setLive] = useState<ChatEntry | null>(null);
  const [working, setWorking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const boxId = useId();

  useEffect(() => {
    let gone = false;
    setEntries([]);
    setLive(null);
    setError(null);
    getChat(jobId).then((c) => { if (!gone) { setEntries(c.entries); setEnabled(c.enabled); } })
      .catch((e) => !gone && setError(e instanceof Error ? e.message : String(e)));
    return () => { gone = true; };
  }, [jobId]);

  useEffect(() => { list.current?.lastElementChild?.scrollIntoView({ block: "nearest" }); }, [entries, live]);

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || live) return;
    setDraft("");
    setError(null);
    const user: ChatEntry = { role: "user", text: message, tools: [], error: null, at: Date.now() / 1000 };
    let reply: ChatEntry = { role: "assistant", text: "", tools: [], error: null, at: Date.now() / 1000 };
    setEntries((e) => [...e, user]);
    setLive(reply);
    setWorking("Thinking…");
    let reload = false;
    try {
      await sendMessage(jobId, message, (ev) => {
        if (ev.type === "text") reply = { ...reply, text: reply.text + ev.text };
        else if (ev.type === "tool_start") setWorking(`Working: ${ev.name.replace(/_/g, " ")}…`);
        else if (ev.type === "tool_done") {
          reply = { ...reply, tools: [...reply.tools, { name: ev.name, summary: ev.summary, is_error: ev.is_error }] };
          setWorking("Thinking…");
        } else if (ev.type === "error") { reply = { ...reply, error: ev.message }; reload = ev.reload; }
        else if (ev.type === "done") reload = ev.reload;
        setLive(reply);
      });
      setEntries((e) => [...e, { ...reply, text: reply.text.trim() }]);
    } catch (e) {
      setEntries((list) => list.filter((x) => x !== user));
      setDraft(message);
      if (e instanceof ApiError && e.status === 503) setEnabled(false);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLive(null);
      setWorking(null);
      if (reload) onChanged();
    }
  };

  const clear = async () => {
    if (!window.confirm("Clear this conversation?")) return;
    try {
      await clearChat(jobId);
      setEntries([]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section className="chat" aria-labelledby={`${boxId}-h`}>
      <div className="chat-head">
        <h2 id={`${boxId}-h`}>Ask the assistant</h2>
        {entries.length > 0 && <button type="button" className="link" onClick={clear} disabled={!!live}>Clear</button>}
      </div>
      {enabled === false ? (
        <p className="muted">The assistant is switched off on this server. Everything else works as usual.</p>
      ) : (
        <>
          <ul className="chat-list" ref={list} aria-live="polite">
            {entries.map((e, i) => <Bubble key={i} entry={e} />)}
            {live && <Bubble entry={live} live={working && <p className="muted small">{working}</p>} />}
          </ul>
          {entries.length === 0 && !live && (
            <div className="chat-suggest">
              <p className="muted small">Tell it what the part is for, or ask anything about printing it.</p>
              <ul>
                {SUGGESTIONS.map((s) => (
                  <li key={s}><button type="button" onClick={() => send(s)} disabled={enabled === null}>{s}</button></li>
                ))}
              </ul>
            </div>
          )}
          {error && <p className="error" role="alert">{error}</p>}
          <form className="chat-form" onSubmit={(e) => { e.preventDefault(); void send(draft); }}>
            <label htmlFor={boxId} className="sr-only">Message to the assistant</label>
            <textarea id={boxId} value={draft} rows={2} maxLength={MAX_MESSAGE} placeholder="Ask about this part…"
                      disabled={!!live || enabled === null} onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(draft); }
                      }} />
            <button type="submit" className="primary" disabled={!!live || !draft.trim() || enabled === null}>Send</button>
          </form>
          <p className="muted small">Answers come from Claude using this app&apos;s own checks. Messages are limited to
            a few per hour.{draft.length > MAX_MESSAGE - 200 ? ` ${MAX_MESSAGE - draft.length} characters left.` : ""}</p>
        </>
      )}
    </section>
  );
}
