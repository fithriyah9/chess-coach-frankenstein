# Spec: Engine Bridge

**Feature ID:** `engine-bridge`  
**Status:** ✅ Implemented  
**Branch:** `feature/engine-bridge`  
**Depends on:** `board-fen` (a valid board must be loaded before analysis)

---

## Overview

Bridge the loaded board position to the Stockfish chess engine via the
UCI protocol. The engine evaluates positions and ranks moves so the coach
layer can identify and explain blunders.

---

## Requirements

### REQ-EB-01 — Stockfish subprocess
The system MUST spawn Stockfish as a managed subprocess using the UCI protocol.
The binary path MUST be configurable via the `STOCKFISH_PATH` environment variable.

### REQ-EB-02 — Position analysis
Given a FEN string, the system MUST return the engine's best move and the
centipawn (cp) evaluation of the position, evaluated at the depth configured
by `ENGINE_DEPTH` (default 15).

### REQ-EB-03 — Move comparison
Given a FEN string and a played move in long-algebraic notation (e.g., `e2e4`),
the system MUST:
1. Evaluate the position before the move.
2. Evaluate the resulting position after the move.
3. Compute the centipawn loss (Δcp = eval_after − eval_best).
4. Classify the move using these thresholds (from White's perspective):

| Δcp | Classification |
|-----|----------------|
| 0–10 | Best / good |
| 11–50 | Inaccuracy |
| 51–150 | Mistake |
| > 150 | Blunder |

### REQ-EB-04 — Mate detection
The system MUST correctly handle positions where Stockfish returns a mate score
(e.g., `M3`). Mate-in-N evaluations MUST be reported alongside centipawn scores,
and a move that misses forced mate MUST be classified as a blunder.

### REQ-EB-05 — Availability check
The system MUST expose a health endpoint that reports whether the Stockfish binary
is accessible and responding. If the engine is unavailable, all analysis endpoints
MUST return HTTP 503.

### REQ-EB-06 — Concurrency safety
The system MUST NOT allow concurrent requests to share the same Stockfish process.
A simple per-request process spawn or a managed single-process queue is acceptable
for the hackathon scope.

---

## API contract (planned)

### `POST /api/engine/analyze`

**Request body:**
```json
{ "fen": "<FEN>", "depth": 15 }
```

**Response — 200:**
```json
{
  "best_move": "d2d4",
  "evaluation": { "type": "cp", "value": 32 },
  "depth": 15
}
```

### `POST /api/engine/compare`

**Request body:**
```json
{ "fen": "<FEN>", "played_move": "f7f6" }
```

**Response — 200:**
```json
{
  "played_move": "f7f6",
  "best_move": "d7d5",
  "eval_before": { "type": "cp", "value": 0 },
  "eval_after":  { "type": "cp", "value": -180 },
  "cp_loss": 180,
  "classification": "blunder"
}
```

### `GET /api/engine/health`

**Response — 200:**
```json
{ "engine": "stockfish", "available": true, "version": "16" }
```

---

## Acceptance criteria

| ID | Criterion |
|----|-----------|
| AC-EB-01 | `POST /api/engine/analyze` returns a best move and evaluation for any legal position. |
| AC-EB-02 | A known blunder (e.g., Fool's Mate after 1.f3) is classified as `"blunder"`. |
| AC-EB-03 | A clearly best move has classification `"best"` or `"good"` and low Δcp. |
| AC-EB-04 | Missing a forced mate (mate-in-1 available, different move played) is classified as `"blunder"`. |
| AC-EB-05 | With an invalid `STOCKFISH_PATH`, the health endpoint returns `available: false` and analysis endpoints return HTTP 503. |
| AC-EB-06 | Two simultaneous `/analyze` requests do not corrupt each other's results. |

---

## Out of scope for this feature

- Multi-line (multipv) analysis.
- Endgame tablebase queries.
- Opening book lookups.
