# Spec: Board FEN Loader

**Feature ID:** `board-fen`  
**Status:** ✅ Implemented  
**Branch:** `feature/board-fen`

---

## Overview

Allow a user to submit any chess position in [FEN notation](https://www.chess.com/terms/fen-chess)
and have the application load, validate, and display that position. This is the
entry point for all subsequent analysis — without a loaded board there is nothing
to analyze or coach.

---

## Requirements

### REQ-BF-01 — FEN acceptance
The system MUST accept a FEN string submitted by the user via the web UI or directly
to the API.

### REQ-BF-02 — Validation
The system MUST validate the FEN string before processing it:
- Syntactic check: correct number of fields (6 for full FEN, or 1 for position-only).
- Semantic check: exactly one white king and one black king on the board.
- The active color, castling rights, en-passant square, and move counters must each
  be in a legal format.

### REQ-BF-03 — Error feedback
If the FEN is invalid, the system MUST return a structured error response with a
human-readable reason so the UI can surface it to the user.

### REQ-BF-04 — Board state response
On success the system MUST return a machine-readable board representation that
includes:
- The normalized FEN string.
- A flat list of pieces with their square, color, and type.
- Legal moves from the current position (long-algebraic notation).
- Whether the position is in check, checkmate, or stalemate.

### REQ-BF-05 — Starting position shortcut
The system MUST accept the string `"startpos"` as a valid FEN alias for the
standard starting position.

### REQ-BF-06 — Frontend board display
The frontend MUST render the loaded position as a visual board using the data
returned by the API (SVG, canvas, or a lightweight JS board library).

---

## API contract (planned)

### `POST /api/board/load`

**Request body:**
```json
{ "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1" }
```

**Success response — 200:**
```json
{
  "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
  "pieces": [
    { "square": "e4", "color": "white", "type": "pawn" }
  ],
  "legal_moves": ["e7e5", "d7d5"],
  "is_check": false,
  "is_checkmate": false,
  "is_stalemate": false
}
```

**Error response — 400:**
```json
{ "error": "invalid_fen", "detail": "No black king found on the board." }
```

---

## Acceptance criteria

| ID | Criterion |
|----|-----------|
| AC-BF-01 | Submitting a valid FEN returns HTTP 200 with `fen`, `pieces`, and `legal_moves` fields. |
| AC-BF-02 | Submitting a syntactically broken FEN returns HTTP 400 with `error: "invalid_fen"`. |
| AC-BF-03 | Submitting a FEN with two white kings returns HTTP 400 with a descriptive `detail`. |
| AC-BF-04 | Submitting `"startpos"` returns the standard opening position. |
| AC-BF-05 | The board is visually updated in the frontend when a valid FEN is loaded. |
| AC-BF-06 | A position in checkmate has `is_checkmate: true` and an empty `legal_moves` list. |

---

## Out of scope for this feature

- Move execution (make a move on the board).
- PGN import.
- Position history / undo.
