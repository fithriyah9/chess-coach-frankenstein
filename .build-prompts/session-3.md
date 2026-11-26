Continue building "Chess Coach Frankenstein" (Sessions 1–2 done: Flask skeleton, specs, board-fen implemented with passing tests).

In THIS session, implement ONLY the engine-bridge feature, following `.kiro/specs/engine-bridge.md`:

1. Implement the engine bridge in the `engine/` package (e.g. `engine/stockfish_bridge.py`): spawn a UCI engine subprocess per request (concurrency-safe per REQ-EB-06), binary path from `STOCKFISH_PATH` env var, depth from `ENGINE_DEPTH` (default 15). Use python-chess's engine API (`chess.engine.SimpleEngine`) if practical.
2. Implement in `app/routes/engine.py`:
   - `POST /api/engine/analyze` — `{fen, depth?}` → `{best_move, evaluation: {type: "cp"|"mate", value}, depth}`.
   - `POST /api/engine/compare` — `{fen, played_move}` → eval before/after, `cp_loss`, and `classification` using the spec's thresholds (0–10 best/good, 11–50 inaccuracy, 51–150 mistake, >150 blunder; missing a forced mate = blunder). Evaluations from the side-to-move perspective must be normalized consistently so cp_loss is never negative.
   - `GET /api/engine/health` — `{engine: "stockfish", available: bool, version}`.
   - If the engine binary is unavailable, analysis endpoints return HTTP 503.
3. IMPORTANT environment note: there is NO Stockfish binary on this machine and it cannot be installed. So for tests, create a tiny fake UCI engine (a small Python script under `tests/` that speaks minimal UCI: responds to `uci`, `isready`, and `go depth N` with a deterministic `info depth ... score cp ...` + `bestmove` line, with simple position-based rules so a known blunder position scores much worse). Point `STOCKFISH_PATH` at the fake engine in tests. The production code path must still work unchanged with a real Stockfish binary.
4. Add pytest tests covering the spec's acceptance criteria as far as the fake engine allows (analyze returns best move + eval, blunder classification, best-move classification, mate-missed = blunder if the fake can express it, invalid STOCKFISH_PATH → health available:false + 503s, two concurrent analyze calls). Run the full test suite (board + engine) and make sure everything passes.
5. Do NOT implement coach or drills logic in this session. Stop after engine-bridge works and summarize.
