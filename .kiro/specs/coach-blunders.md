# Spec: AI Coach — Blunder Explanations

**Feature ID:** `coach-blunders`  
**Status:** ✅ Implemented  
**Branch:** `feature/coach-blunders`  
**Depends on:** `engine-bridge` (move classifications must be available)

---

## Overview

Take the engine's raw move classification and pass it to an LLM to generate a
short, plain-language explanation of *why* a move was a blunder, what the correct
plan was, and what concept the player should study. This is the "AI coach" layer
that makes the app feel like a real training tool rather than just an engine
output viewer.

---

## Requirements

### REQ-CB-01 — Blunder explanation
Given a blunder or mistake classification from the engine bridge, the system MUST
request an explanation from the configured LLM and return it as a human-readable
string.

The explanation MUST include:
- What was wrong with the played move (tactical or strategic reason).
- What the best move achieves instead.
- A one-sentence "concept label" (e.g., "Fork avoidance", "King safety", "Passed pawn promotion").

### REQ-CB-02 — Prompt construction
The system MUST construct the LLM prompt programmatically from structured data
(FEN, played move, best move, cp_loss, side to move). The prompt MUST NOT be
hardcoded as a raw string in route handlers — it must come from a dedicated
prompt builder function.

### REQ-CB-03 — Explanation length
The LLM response MUST be constrained to ≤120 words to keep coaching feedback
scannable.

### REQ-CB-04 — Tone
The coach MUST use an encouraging, instructive tone. It MUST NOT be sarcastic or
discouraging.

### REQ-CB-05 — LLM provider abstraction
The LLM client MUST be behind an abstraction layer so the provider (OpenAI,
Anthropic, local Ollama) can be swapped via config without changing route code.

### REQ-CB-06 — Provider error handling
If the LLM API returns an error or times out, the system MUST return HTTP 502 with
`{ "error": "coach_unavailable" }`. It MUST NOT surface raw LLM error messages to
the client.

### REQ-CB-07 — Session summary
After analyzing a full game (sequence of moves), the system MUST be able to return
a summary of:
- Number of blunders, mistakes, and inaccuracies.
- The top 3 most costly blunders with their explanations.
- An overall recommended study theme.

---

## API contract (planned)

### `POST /api/coach/explain`

**Request body:**
```json
{
  "fen": "<FEN before move>",
  "played_move": "f7f6",
  "best_move": "d7d5",
  "cp_loss": 180,
  "classification": "blunder",
  "side": "black"
}
```

**Response — 200:**
```json
{
  "explanation": "Playing f6 weakens the g6–h7 diagonal and creates a hole on g6 that White's knight can exploit. The correct plan was d5, challenging the center and keeping the position solid. Concept: King safety.",
  "concept_label": "King safety"
}
```

**Response — 502:**
```json
{ "error": "coach_unavailable" }
```

### `GET /api/coach/summary`

Requires a session identifier (cookie or query param) that ties together a
sequence of previously explained blunders.

**Response — 200:**
```json
{
  "blunders": 2,
  "mistakes": 1,
  "inaccuracies": 3,
  "top_blunders": [ { "move": "f7f6", "cp_loss": 180, "explanation": "..." } ],
  "recommended_theme": "King safety"
}
```

---

## Acceptance criteria

| ID | Criterion |
|----|-----------|
| AC-CB-01 | A known blunder input returns an explanation mentioning the played move and best move. |
| AC-CB-02 | The explanation is ≤120 words. |
| AC-CB-03 | The response includes a non-empty `concept_label`. |
| AC-CB-04 | A simulated LLM API failure (mock returning 500) causes the endpoint to return HTTP 502, not 500. |
| AC-CB-05 | Swapping the LLM provider in config (e.g., changing `COACH_MODEL`) requires no code changes in route handlers. |
| AC-CB-06 | The session summary correctly aggregates blunder/mistake/inaccuracy counts across a sequence of moves. |

---

## Out of scope for this feature

- Streaming LLM responses.
- Voice narration of explanations.
- Multi-language explanations (English only for now).
