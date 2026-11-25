#!/bin/sh
# PreToolUse guard: block edits to .env files (not .env.example) and writes that contain an API key.
# Receives the tool call as JSON on stdin. Exit 2 blocks the call and shows stderr to the agent.
input=$(cat)
if printf '%s' "$input" | grep -Eq '(^|[^A-Za-z])\.env("|[^.A-Za-z_-])'; then
  echo "Blocked: .env holds secrets. Edit .env.example instead, and tell the user to change .env themselves." >&2
  exit 2
fi
if printf '%s' "$input" | grep -Eq 'sk-ant-[A-Za-z0-9_-]{20,}'; then
  echo "Blocked: this write contains what looks like an Anthropic API key." >&2
  exit 2
fi
exit 0
