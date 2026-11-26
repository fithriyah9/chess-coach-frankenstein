# Chess Coach Frankenstein — Steering

## Project purpose

A chess training web app stitched from three distinct parts ("Frankenstein"):

1. **Python chess engine** (Stockfish via UCI) — the analysis brain  
2. **Board scanner** (python-chess FEN parser) — load any position from a FEN string  
3. **AI coach layer** (LLM) — explain the player's biggest blunders in plain language and generate targeted drills  

Built for the **Kiroween 2026 Hackathon, Frankenstein category**.

---

## Architecture

```
Browser (static HTML/CSS/JS)
        │
        │  HTTP (JSON)
        ▼
Flask application  (app/)
  ├── /api/board    — FEN loading, board state
  ├── /api/engine   — Stockfish analysis, move comparison
  ├── /api/coach    — LLM blunder explanations
  └── /api/drills   — drill generation and feedback
        │
        ���── engine/              Python chess engine bridge
        │     ├── stockfish_bridge.py
        │     ├── evaluator.py
        │     └── move_scorer.py
        │
        └── LLM provider (OpenAI-compatible API, via httpx)
```

### Data flow

```
FEN string
   → python-chess validates and loads the board
   → Stockfish evaluates before/after each move
   → move_scorer classifies blunders (Δcp threshold)
   → LLM receives: position + played move + best move + evaluation delta
   → LLM returns plain-language explanation + recommended drill theme
   → Drill generator creates a targeted practice position
```

---

## Coding conventions

### Python

- **Python 3.12+**
- **Flask 3.x** application factory pattern (`create_app()`), blueprints per feature
- One blueprint per feature domain: `board`, `engine`, `coach`, `drills`
- All route handlers return JSON via `flask.jsonify`; never return raw strings from API routes
- Use `flask.abort(code)` for error responses; a registered error handler maps codes to JSON
- Configuration via environment variables loaded by `python-dotenv`; never hardcode secrets
- Type hints on all function signatures; use `typing` from stdlib, not third-party
- Format with `ruff format`; lint with `ruff check`
- Test files live in `tests/` and mirror the `app/` structure

### JavaScript

- Vanilla JS, no framework — keep it simple for a hackathon
- One file per feature (`board.js`, `coach.js`, `drills.js`), loaded lazily in the relevant template block
- `fetch()` for all API calls; always handle the rejection path

### Git

- Branch naming: `feature/<spec-name>` (e.g., `feature/board-fen`)
- Commit messages: imperative, present tense, ≤72 chars (`Add FEN validation endpoint`)
- Do not commit `.env` or compiled binaries

### Error handling

- Stockfish subprocess errors → 503 with `{"error": "engine_unavailable"}`
- Invalid FEN → 400 with `{"error": "invalid_fen", "detail": "<reason>"}`
- LLM API errors → 502 with `{"error": "coach_unavailable"}`

---

## Feature specs index

| Spec | File | Status |
|------|------|--------|
| Board FEN loader | `.kiro/specs/board-fen.md` | 📋 Specced |
| Engine bridge | `.kiro/specs/engine-bridge.md` | 📋 Specced |
| Coach blunders | `.kiro/specs/coach-blunders.md` | 📋 Specced |
| Drills | `.kiro/specs/drills.md` | 📋 Specced |

---

## Key dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| Flask | 3.1.0 | Web framework |
| chess | 1.11.1 | Board representation, FEN parsing, move generation |
| httpx | 0.28.1 | LLM API HTTP client |
| python-dotenv | 1.1.0 | Env var loading |
| Stockfish binary | ≥16 | UCI chess engine (external, not in repo) |
