# Requirements: Web app

## Introduction
The web app is where a person who has never used a slicer drops in a model and learns, in plain language, whether
it will print and how. It talks only to the API from spec 04. The chat assistant (a later spec) will sit in this
layout, so the layout leaves room for it.

## Glossary
- **Card:** a panel in the right-hand column: Risks, Orientation, Settings, Estimate.
- **Viewer:** the 3D view in the middle, with view modes Solid, See-through and Print preview.

## Requirements

### Requirement 1: Start without friction
1. WHEN the app opens for the first time THEN it SHALL create a workspace silently and keep the token in the browser.
2. The empty screen SHALL show a drop zone that accepts STL, 3MF, OBJ and STEP, a file picker button, and the sample
   models to try with one click.
3. While a file uploads and is checked, the app SHALL show progress and what it is doing ("Repairing the mesh…").
4. WHEN an upload fails THEN the app SHALL show the API's plain message and keep the drop zone ready.

### Requirement 2: Say what the part is for
1. After an upload the app SHALL ask, in one short panel, what the part is for, where it will be used, and what
   matters most, each with "skip". The answers SHALL be saved as the job's context, then settings are recommended.
2. The panel SHALL be reachable again later from the Settings card.

### Requirement 3: See the part and its risks
1. The viewer SHALL show the part in its print position on the chosen printer's bed, with the bed outline at the
   printer's real size.
2. Faces involved in a risk SHALL be coloured by severity, and severity SHALL also be shown by an icon and a word,
   never by colour alone.
3. Selecting a risk in the Risks card SHALL highlight only its faces and turn the camera towards them; selecting it
   again or pressing Escape SHALL clear it.
4. The viewer SHALL support orbit, pan and zoom with mouse, trackpad and touch, and a "fit to view" button.
5. See-through mode SHALL make the surface translucent so cavities and inner walls show.
6. The viewer SHALL stay responsive (at least 30 frames per second on a laptop) with a 300,000-triangle mesh.

### Requirement 4: Risks card
1. The card SHALL list every risk, worst first, with its title, the explanation, and the suggestion.
2. WHEN the units look wrong THEN the card SHALL offer a one-click "Scale to millimetres" action.
3. WHEN the scan could not check something THEN the card SHALL say what was not checked.

### Requirement 5: Orientation card
1. The card SHALL list the suggested orientations with their reason and their numbers (support area, height, bed
   contact, risk counts), marking the current one.
2. Choosing one SHALL apply it and re-check the risks.

### Requirement 6: Settings card
1. The card SHALL show printer, material, nozzle, layer height, infill and pattern, walls, top and bottom layers,
   supports and adhesion, each with the reason it was recommended.
2. Every value SHALL be editable with a control that only offers valid values (for example layer heights allowed
   for the nozzle).
3. Materials SHALL be listed with their verdict (good, ok, poor) and reason for this part, and any compatibility
   warning SHALL be shown next to the choice.
4. The user SHALL be able to add a custom printer or material from the card; custom ones are labelled "custom".
5. A "Recommend again" button SHALL re-run the recommendation.

### Requirement 7: Estimate card
1. The card SHALL show print time, filament weight and length, the split into part, supports and skirt or brim, and
   the cost in the workspace currency, with the estimate note from spec 03 always visible.
2. A rough estimate SHALL be labelled "Rough estimate" with its reason.
3. The card SHALL offer the G-code download.

### Requirement 8: Print preview
1. In Print preview mode the viewer SHALL draw the toolpath, coloured by kind, with a legend that also shows each
   kind's filament and approximate time.
2. A layer slider SHALL show the print up to a chosen layer, with that layer's height and approximate time, and
   SHALL respond within 100 ms on a toolpath of 1 million moves.
3. Kinds SHALL be switchable on and off from the legend.

### Requirement 9: Keep results honest
1. WHEN a result is stale THEN its card SHALL say so and offer to update it; a stale estimate SHALL never be shown
   as current.
2. After a change of settings or orientation, the risks SHALL be re-checked automatically; slicing SHALL run only
   when asked (it takes seconds).
3. WHEN the API answers 409 for an old version THEN the app SHALL reload the job and retry the change once.

### Requirement 10: My parts
1. A side list SHALL show the workspace's parts, newest first, with name and worst risk; it SHALL allow opening,
   renaming and deleting (with confirmation).

### Requirement 11: Layout and access
1. The layout SHALL have three columns at 1280 px and wider (parts list, viewer, cards) and SHALL stack the cards
   under the viewer below 1024 px, staying usable at 768 px.
2. Every control SHALL be reachable by keyboard and have a visible label or accessible name.
3. Text SHALL meet WCAG AA contrast.
4. The layout SHALL leave a place for the chat assistant below the viewer.
