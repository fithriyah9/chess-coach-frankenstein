Continue building "Chess Coach Frankenstein" (Sessions 1–3 done: skeleton, board-fen, engine-bridge; 52 tests passing).

In THIS session, implement ONLY the coach-blunders feature, following `.kiro/specs/coach-blunders.md`:

1. LLM provider abstraction (REQ-CB-05) in a new module (e.g. `app/coach/llm.py` or `engine/coach_llm.py` — follow the existing project layout):
   - A provider interface with one method: given a prompt string, return explanation text.
   - An HTTP provider configurable purely via env vars (`COACH_PROVIDER`, `COACH_MODEL`, `COACH_API_BASE`, `COACH_API_KEY`) that POSTs to an OpenAI-compatible chat completions endpoint. Route code must not change when config changes.
   - A built-in deterministic "local" provider (template/rule-based, no network) used as the DEFAULT when no API key is configured: it composes a ≤120-word encouraging explanation from the structured data (played move, best move, cp_loss, classification, simple heuristics for a concept label such as king safety / hanging piece / center control). This keeps the app fully working offline.
   - Provider errors/timeouts must raise a dedicated exception.
2. A dedicated prompt builder function (REQ-CB-02) that builds the LLM prompt from structured data (fen, played_move, best_move, cp_loss, classification, side) — not hardcoded in route handlers. The prompt must instruct: ≤120 words, encouraging tone, include what was wrong, what the best move achieves, and end with a "Concept: <label>" line. The route parses the concept label out of the response (with a sensible fallback).
3. Endpoints in `app/routes/coach.py`:
   - `POST /api/coach/explain` per the spec contract → `{explanation, concept_label}`; on provider failure → HTTP 502 `{error: "coach_unavailable"}` (never leak raw provider errors).
   - Session summary (REQ-CB-07): `explain` accepts an optional `session_id` in the request body; results are stored in a simple in-memory store keyed by session_id. `GET /api/coach/summary?session_id=...` returns `{blunders, mistakes, inaccuracies, top_blunders (top 3 by cp_loss, with move/cp_loss/explanation), recommended_theme}` per the spec contract. Unknown session → counts all zero and empty lists.
4. Frontend (modest): in the Coach panel of `templates/index.html` + `static/js/`, add a "played move" input and an "Explain my move" button that: calls `/api/engine/compare` for the loaded FEN + played move, then `/api/coach/explain` with the result, and displays classification, cp_loss, explanation, and concept label. Keep the existing board code working.
5. Tests: pytest with a fake provider (and a failing provider) covering the spec's acceptance criteria: explanation mentions played + best move, ≤120 words, non-empty concept_label, provider failure → 502 (not 500), provider swap via config only, summary aggregates counts across a sequence. IMPORTANT: wrap every test-suite run in `timeout 120` — an earlier engine test run deadlocked on a subprocess; do not let that happen again. Run the FULL suite and make sure all tests (old + new) pass.
6. Do NOT implement drills in this session. Stop after coach-blunders works and summarize.
