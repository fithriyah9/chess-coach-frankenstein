# BUILD LOG — Chess Coach Frankenstein (Kiroween 2026)

## Status: Sessions 1–5 COMPLETE & verified — full suite 109/109 (Session 5 polish finished 2026-11-26; Kiro throttle window had reset)

---

## RUN 2 — Alternate engine `--v2` (2026-11-25, user's explicit choice)

Mode/flag used: `kiro-cli chat --v2 --no-interactive --trust-all-tools "<prompt>"` (i.e. `--agent-engine v2`). The previous default-engine runs (Run 1, below) appear to have used the V3 engine (default with `--trust-all-tools`). **The V2 engine does NOT hit the `ServerConnectionResetError`** — file writes stream fine. New failure mode instead: intermittent service throttling (`code -32603: The request was throttled by the service`), handled with cooldown waits + `--resume`; the account ended the run hard-throttled (even fresh sessions rejected instantly).

### Session 1 — Skeleton + /.kiro (COMPLETE)
- Chose **Flask** over FastAPI (blocking Stockfish subprocess calls, small API surface, blueprints map to feature domains).
- Created: `app/__init__.py` (app factory, 4 blueprints at `/api/board|engine|coach|drills`), `app/routes/{board,engine,coach,drills}.py` stubs, `run.py`, `requirements.txt` (Flask 3.1.0, python-chess 1.11.1, httpx, python-dotenv, ruff — pinned), `.env.example`, `.gitignore`, `templates/index.html`, `static/css/main.css`, `static/js/main.js`, `engine/__init__.py` + `engine/README.md`.
- `.kiro/steering.md` (note: file at `.kiro/steering.md`; the `.kiro/steering/` dir is empty) + 4 spec files in `.kiro/specs/` (board-fen, engine-bridge, coach-blunders, drills — each with requirements + acceptance criteria).
- README.md with concept, text architecture diagram, <15-min setup. App verified booting by the agent.

### Session 2 — Board + FEN (COMPLETE)
- `POST /api/board/load` per spec contract (validation incl. one-king-per-side, `"startpos"` alias, structured 400s), frontend board rendering (Unicode glyphs), FEN input UI.
- Fix made by agent: `template_folder="../templates"` in the app factory.
- Tests: `tests/test_board_load.py` — 19 tests. Verified independently: 19 passed.

### Session 3 — Engine bridge (COMPLETE)
- `engine/stockfish_bridge.py` (`analyse` / `compare` / `health`; fresh UCI subprocess per request = concurrency-safe; `STOCKFISH_PATH` / `ENGINE_DEPTH` env; cp_loss from mover's perspective, spec thresholds; mate handling; `EngineUnavailableError` → 503s).
- No Stockfish binary exists on this VM and apt cannot install one (no package / no lock privileges), so tests use `tests/fake_stockfish.py` — a deterministic fake UCI engine (python-chess based). Production path works unchanged with a real Stockfish via `STOCKFISH_PATH`.
- Incident: the first full-suite run deadlocked ~7 min on the fake-engine subprocess (pytest pid 3514 / fake pid 3573); the hung processes were killed externally, after which the agent re-ran with `timeout` guards and fixed the remaining failures (incl. `OSError` wrapping in `_open_engine`).
- Tests: 33 engine tests; full suite 52/52. Verified independently: 52 passed.

### Session 4 — Coach blunders (COMPLETE, after throttle cooldowns)
- First attempt died mid-run with throttling after creating `app/coach/__init__.py` + `app/coach/llm.py`; an immediate resume was throttled too; after a ~4-min cooldown the resume completed.
- `app/coach/llm.py`: provider abstraction (`LLMProvider` ABC, OpenAI-compatible `HTTPProvider` configured purely via `COACH_PROVIDER`/`COACH_API_BASE`/`COACH_API_KEY`/`COACH_MODEL`, deterministic offline `LocalProvider` as default, `CoachProviderError`). `app/coach/prompt.py`: `build_prompt()` (≤120 words, encouraging, trailing `Concept: <label>`).
- `POST /api/coach/explain` → `{explanation, concept_label}`; provider failure → 502 `coach_unavailable`. Optional `session_id` + in-memory store; `GET /api/coach/summary?session_id=...` aggregates counts / top-3 / theme.
- Frontend: coach panel chains `/api/engine/compare` → `/api/coach/explain` (`static/js/coach.js`).
- Tests: 30 coach tests; full suite 82/82, ruff clean. Verified independently: 82 passed.

### Session 5 — Drills (COMPLETE — polish finished 2026-11-26, see Run 3 below)
- `engine/drill_library.json`: 25 curated entries, 5 per core concept (King safety, Tactical fork, Pin and skewer, Passed pawn, Back-rank weakness), mixed difficulties. Two defective entries (ps-001 invalid position, pp-002 illegal move b7b8q) were found and fixed; final library verified clean externally (every FEN valid, every correct_move legal per python-chess).
- `app/routes/drills.py`: generate / next / submit implemented and routes registered; `static/js/drills.js` created; drills panel wired into `templates/index.html`.
- External endpoint check (Flask test client): generate → 200 (ks-001), submit wrong move → 200 `{correct: false, correct_move: "e1g1", explanation, session_score}`, unknown concept → 404. **Suspected deviation:** `GET /api/drills/next` returned ks-001 again for the same session that `generate` had already presented it to — possibly violating REQ-DR-07 / AC-DR-04 (no repeats in a session). Needs confirmation/fix in the follow-up.
- At the time, polish was blocked by hard throttling (two further attempts rejected instantly with `-32603`): drills-panel CSS, `tests/test_drills.py`, spec/README status updates, drills-inclusive suite run. All finished in Run 3 (below). The pre-existing suite still passed 82/82 (no regressions).

## RUN 3 — Session 5 polish via `--v2` (2026-11-26)

One narrow `kiro-cli chat --v2 --no-interactive --trust-all-tools --trust-workspace` session. **No throttling and no connection resets this time** — the account's throttle window had reset; the session ran to completion in ~2 minutes.

- **`/api/drills/next` repeat — NOT a bug.** The agent reproduced the exact scenario (generate → next, same `session_id`) across all 5 concepts: no repeat. `generate` and `next` already share one `session["presented"]` list via `_get_or_create_session`, so REQ-DR-07 / AC-DR-04 were already satisfied. **No change to `app/routes/drills.py`.** (The Run-2 observation was most likely two different sessions — generate without a client-supplied session_id creates a fresh server-side session.)
- **`tests/test_drills.py` written: 27 tests, all passing.** Covers library integrity (all 25 FENs legal, every correct_move legal per python-chess, ≥5 per concept), generate for each concept, correct/incorrect submit (incl. alternative-move acceptance and resubmit no-double-count), unknown drill/concept 404s, generate→next no-repeat, full-cycle no-repeat per concept, exhausted-concept 404, session score sequence, session isolation. One test initially assumed `total` counts submits; fixed to match the actual (spec-consistent) behaviour where presenting a drill increments `total`.
- **Drills CSS added** to `static/css/main.css` (`.drill-row`, `.drill-select`, `.drill-badge`, `.drill-instruction`, `.drill-move-row`, `.drill-feedback` correct/incorrect variants, `.drill-score`, `.btn-secondary`) using the existing design tokens.
- **Status updates:** all four `.kiro/specs/*.md` Status lines now `✅ Implemented`; README development-status table marks all four features implemented.
- **Full suite: 109/109 passed** (82 previous + 27 new). Independently re-verified after the session: `109 passed in 4.54s`. Note: the project directory is not a git repository, so no git diff is available; changes were verified by direct file inspection.

### Final smoke test (external, live server)
- `python run.py` → homepage `GET /` = 200 ("Chess Coach Frankenstein"), `POST /api/board/load` = 200, `GET /api/engine/health` = `{available: false}` (correct — no Stockfish binary on this VM). Server stopped after the check.

### Remaining toward submission (deadline Dec 5, 05:00 WIB)
1. ~~Session 5 polish~~ — DONE in Run 3 (2026-11-26): CSS, test_drills.py, spec/README status, `/next` repeat investigated (not a bug), full suite 109/109.
2. Optional: provide a real Stockfish binary via `STOCKFISH_PATH` for live engine analysis (fake engine covers tests only).
3. Later (not part of this build): public GitHub repo with `/.kiro` at root, working app URL, demo video <3 min on YouTube, Devpost submission + Kiro usage write-up.

---

## RUN 1 — Default engine (superseded by Run 2)

## Status at the time: BLOCKED at Session 1 (network/connection resets from Kiro service)

## Setup verified
- `kiro-cli` 3.6.0, logged in with Builder ID, email honda768a@gmail.com (`kiro-cli whoami`).
- Non-interactive invocation: `kiro-cli chat --no-interactive --trust-all-tools --trust-workspace "<prompt>"` run inside the project dir.
- Credit balance: **not exposed by the CLI** — no `usage` command exists; `kiro-cli profile` is Pro-only. Balance before = 50 free credits (per account setup). Balance after the two failed attempts = unknown (the CLI printed no credit figures in either run; partial model turns may or may not have been charged).

## Session 1 — Skeleton + /.kiro (NOT completed; 2 attempts)
Prompt: `.build-prompts/session-1.md` (verbatim from the starter pack).

- Attempt 1 (~51 s): model planned the file layout, then every Write File tool call aborted.
  Exact error: `Error: Your connection was interrupted. Please try again in a moment. (code -32000): {"errorType":"ServerConnectionResetError","retryErrorType":"TRANSIENT"}`
  Files written: none.
- Attempt 2 (~21 s): model chose **FastAPI** (async, free OpenAPI docs, Pydantic contracts), created the directory skeleton, then the same `ServerConnectionResetError` aborted the run at the first file-write batch.
  Files written: none. Directories created: `.kiro/specs/`, `.kiro/steering/`, `app/routers/`, `app/static/css/`, `app/static/js/`, `app/templates/`, `engine/`.

Failure pattern: model turns, reads, and mkdir succeed; the connection resets when file-write tool calls stream. Both runs went through this VM's egress proxy (EnvHttpProxyAgent warning in CLI output). Stopped after the allowed retry to protect the 50-credit budget.

## Sessions 2–5
Not run — gated on Session 1 completing.

## Smoke test
Not run — no app code exists yet.

## Remaining toward submission (deadline Dec 5, 05:00 WIB)
1. Unblock Session 1 (retry when the Kiro connection is stable; possible levers: retry later, try `--v2` engine, or run from a network without the resetting proxy).
2. Sessions 2–5 per the starter pack (board+FEN → engine bridge → coach blunders → drills), verifying disk output after each.
3. Local smoke test (start server, curl homepage).
4. Later (not part of this build): public GitHub repo with `/.kiro` at root, working app URL, demo video <3 min on YouTube, Devpost submission + Kiro usage write-up.
