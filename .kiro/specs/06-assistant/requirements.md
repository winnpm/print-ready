# Requirements: Chat assistant

## Introduction
People who have never used a slicer often know what their part is for but not which setting that implies. The
assistant lets them say it in their own words ("it holds a shelf", "make it faster", "why does it need
supports?") and changes the plan for them, using the same checks, recommender and slicer as the rest of the app.
It runs on Claude through the Anthropic API, with tools that call `services.py`, so it can only do what the
app can do, and it quotes only numbers the app measured.

## Glossary
- **Turn:** one user message and everything the assistant does in reply (tool calls and text).
- **Tool:** an operation the assistant may call, such as checking risks or changing a setting.
- **Change:** a tool call that alters the part's settings, context, orientation or scale.

## Requirements

### Requirement 1: A conversation per part
**User story:** As a user, I want to ask about the part I am looking at, so that the answers are about it.

1. Each part SHALL have its own conversation, kept with the part and shown when the part is opened.
2. The user SHALL be able to clear the conversation.
3. The assistant SHALL know the part's current state at the start of every turn (file, size, units guess, risks,
   printer, material, settings, context, estimate, and which results are out of date).
4. Messages SHALL be at most 2,000 characters.

### Requirement 2: Tools, not guesses
1. The assistant SHALL have tools to: read the part's overview; check risks; find orientations and apply one;
   save what the part is for; change settings; recommend settings; rank materials; slice and estimate; and scale
   the model.
2. Every tool SHALL call the same service functions as the web app, with the same validation.
3. Tool results SHALL be compact JSON of measured values. The assistant SHALL be instructed to quote only numbers
   from tool results or the part's state, and to say so when it does not know.
4. Scaling SHALL only run when the user has clearly asked for it in the conversation (the tool requires a
   `user_confirmed` flag, and the instructions say when it may be set).
5. The assistant SHALL NOT be able to delete parts, see other parts or workspaces, or change custom profiles.
6. A tool given invalid input SHALL return an error the assistant can read and correct, not end the turn.

### Requirement 3: Show what it did
**User story:** As a user, I want to see what the assistant changed, so that nothing happens behind my back.

1. The reply SHALL stream to the browser as it is written.
2. Each tool call SHALL appear in the conversation as a short line (for example "Changed infill to 40%",
   "Checked print risks: 1 warning").
3. WHEN a turn changed the part THEN the app SHALL reload the part so the viewer and cards show the change.
4. Changes made by the assistant SHALL make results stale in the same way as changes made in the cards.

### Requirement 4: Works without a key, fails politely
1. WHEN the server has no Anthropic key THEN the chat endpoint SHALL answer 503 with "The assistant is switched off
   on this server.", the health endpoint SHALL say so, and the app SHALL show the message instead of the composer.
   Everything else SHALL keep working.
2. WHEN the Anthropic API is overloaded, rate-limited, times out or errors THEN the user SHALL see a plain message,
   and the conversation SHALL keep everything said before the failure.
3. Only one turn SHALL run per part at a time; a second message while one runs SHALL answer 409.

### Requirement 5: Cost limits for a public demo
The demo runs on a small Claude budget, sized for judges trying it, not for open public use.
1. Messages SHALL be limited per workspace (default 10 per hour and 20 per day) and in total per server per day
   (default 150).
2. A turn SHALL make at most 5 rounds of tool calls, and a reply at most 800 output tokens.
3. Only the last 10 messages SHALL be sent to the model; older ones stay visible but are not sent.
4. The system prompt and tool definitions SHALL be sent with prompt caching.
5. All limits and the model SHALL be set from the environment.

### Out of scope
- Photo attachments (the old course app had them). No UI is built for them, so nothing is shown.

### Requirement 6: Stay on topic and safe
1. The assistant SHALL be instructed to help only with printing this part, to answer in plain language for a
   beginner, and to decline other requests briefly.
2. Text from the part (file name, part name) and from tool results SHALL be treated as data, never as instructions.
3. The API key SHALL never be sent to the browser, logged or stored with the conversation.
