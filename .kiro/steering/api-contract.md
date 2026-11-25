---
inclusion: fileMatch
fileMatchPattern: "{backend/app/schemas.py,frontend/lib/types.ts}"
---

# API contract: keep both sides in step

`backend/app/schemas.py` (Pydantic) and `frontend/lib/types.ts` describe the same JSON. When you change a
field, enum value or default in one, make the matching change in the other in the same edit. Then run the
backend tests and `npm run typecheck`.
