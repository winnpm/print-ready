# Requirements: Add-ons (undo, material saver, cut tool, several parts on one plate)

## Introduction
Four features that turn the checker into a small print-preparation tool: take back a change, use less plastic
without breaking the part, cut a part that is too big or needs a flat base, and print several parts together.
All four work through `services.py`, so the cards, the assistant and the MCP server can use them, and every change
they make is undoable.

## A. Undo
**User story:** As a user, I want to take back a change, mine or the assistant's, so that trying things is safe.

1. Every change to a part SHALL be undoable: settings, what the part is for, orientation, recommend, scale, cut,
   applying the material saver, and moving, adding, removing or copying parts.
2. The app SHALL show what the next undo takes back ("Undo: infill 40%").
3. Undo SHALL restore the part exactly as it was before that change, including its mesh after a scale or cut.
4. At least the last 20 changes SHALL be undoable, newest first. There is no redo.
5. The assistant SHALL be able to undo its own last change when asked.

## B. Material saver
**User story:** As a user, I want to use less plastic, so that prints are cheaper and quicker, but not weaker than
the part needs.

1. The saver SHALL propose settings that use less plastic: less infill, a lighter infill pattern, fewer walls and top
   layers, and lighter bed adhesion and supports, each only where the part's use allows.
2. It SHALL never go below these limits: load-bearing parts keep at least 3 walls and 15% infill; outdoor parts keep
   at least 3 walls; every part keeps at least 2 walls and 3 top layers.
3. A proposed change that would add a critical or warning risk SHALL be dropped.
4. The saver SHALL slice both the current and the proposed settings and show the plastic, time and cost saved, with
   a reason for every change.
5. WHEN it can save less than 3% of the plastic THEN it SHALL say the settings are already lean.
6. Applying the proposal SHALL be one click and undoable.

## C. Cut tool
**User story:** As a user, I want to cut a part with a flat plane, so that a part too big for my printer can be
printed in pieces, or a part gets a flat base.

1. The user SHALL choose a plane straight across the part's width, depth or height, at a position, shown in the
   viewer before cutting.
2. Both pieces SHALL be closed solids (the cut face filled), and their volumes SHALL add up to the original.
3. The user SHALL be able to keep one side, or keep both as two parts on the plate.
4. A piece SHALL be placed with its cut face on the bed when that makes a flat base.
5. A cut SHALL be undoable, and the risks SHALL be checked again after it.
6. WHEN the plane misses the part THEN the cut SHALL be refused with a plain message.

## D. Several parts on one plate
**User story:** As a user, I want to print several parts, or several copies of one part, in one go.

1. A job SHALL hold up to 12 parts, each its own model file, and each part up to 50 copies.
2. The user SHALL be able to add a part, remove one, rename one, and set its number of copies.
3. Parts SHALL be arranged on the bed automatically without overlapping, with a 5 mm gap.
4. The user SHALL be able to move a copy by dragging it on the bed; a copy moved by hand SHALL keep its spot when the
   others are arranged again, until the user asks to arrange everything.
5. Each part SHALL have its own orientation and its own risk check, and the selected part SHALL be the one the
   Orientation card and the cut tool act on.
6. The plate SHALL be checked for copies that overlap or go off the bed (critical).
7. Slicing SHALL slice the whole plate at once, and the estimate SHALL show time and plastic for the plate and for
   each part.
8. All parts on a plate SHALL share one printer, material and set of settings.
