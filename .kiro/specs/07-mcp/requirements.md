# Requirements: MCP server

## Introduction
PrintReady's checks are useful where the model is made, not only in a browser. This spec exposes them to an AI IDE
(Kiro) through the Model Context Protocol, so a designer can ask "will this part print?" next to the CAD file,
with no upload. The server reuses `services.py`, so its answers match the web app and the assistant.

## Requirements

### Requirement 1: Check a model from the IDE
**User story:** As a designer working in Kiro, I want to check a model file in my project, so that I can fix the
design before I print it.

1. `check_model(path, purpose?, printer?, material?, estimate?)` SHALL load the file, check its risks, recommend
   settings with a reason for each, and (unless `estimate` is false) slice it for time, plastic and cost.
2. `purpose` SHALL be free text ("outdoor bracket holding 2 kg"); the server SHALL map it to the app's use,
   environment and priorities by plain keyword rules, and SHALL report how it read it.
3. `printer` and `material` SHALL be profile ids; an unknown id SHALL return an error that lists the valid ones.
4. The result SHALL include the part's size and units guess, every risk (type, severity, why, what to do), the
   settings with reasons, the estimate with its note, and whether the part is ready to print.
5. `check_model(..., orient=true)` SHALL also return the best orientations and check the best one.

### Requirement 2: Discover what can be checked
1. `list_models` SHALL list the model files the server may read (at most 200).
2. `list_profiles` SHALL list printer and material ids with their names.

### Requirement 3: Same answers as the web app
1. The server SHALL call the service functions the web app uses, and SHALL NOT re-implement any check.

### Requirement 4: Safe file access
1. Only files under the allowed folders (default: the bundled samples and the project, mounted read-only) SHALL be
   read; any other path, including one that escapes with `..` or a symbolic link, SHALL be refused with the allowed
   folders named.
2. Only STL, 3MF, OBJ and STEP files SHALL be read, and the upload size limit SHALL apply.
3. The server SHALL keep nothing between runs: its data folder is temporary and removed on exit.

### Requirement 5: One command
1. The server SHALL start from `.kiro/settings/mcp.json` with one Docker command, over stdio, with no API key.
