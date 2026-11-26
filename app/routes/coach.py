"""Coach blueprint — AI-generated blunder explanations.

Endpoints:
    POST /api/coach/explain   Explain a blunder in plain language
    GET  /api/coach/summary   Return a session coaching summary

REQ-CB-06: Provider errors → HTTP 502 {"error": "coach_unavailable"}.
           Raw LLM error messages are never surfaced to the client.
REQ-CB-07: explain accepts an optional session_id; results are stored in an
           in-memory store so GET /api/coach/summary can aggregate them.
"""

import re
from collections import defaultdict
from typing import Any

from flask import Blueprint, jsonify, request

from app.coach.llm import CoachProviderError, get_provider
from app.coach.prompt import build_prompt

coach_bp = Blueprint("coach", __name__)

# ---------------------------------------------------------------------------
# In-memory session store
# REQ-CB-07: keyed by session_id → list of move records
# ---------------------------------------------------------------------------

# Structure: { session_id: [ { move, cp_loss, classification, explanation }, … ] }
_SESSION_STORE: dict[str, list[dict[str, Any]]] = defaultdict(list)

# Classifications ranked by severity (descending) for recommended_theme logic.
_SEVERITY = {"blunder": 3, "mistake": 2, "inaccuracy": 1}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_RE_CONCEPT = re.compile(r"Concept:\s*(.+?)\.?\s*$", re.IGNORECASE | re.MULTILINE)


def _parse_concept(text: str) -> str:
    """Extract the concept label from the LLM/local response.

    Looks for a line ending with 'Concept: <label>' (case-insensitive).
    Falls back to "Chess fundamentals" if not found.
    """
    m = _RE_CONCEPT.search(text)
    if m:
        return m.group(1).strip().rstrip(".")
    return "Chess fundamentals"


def _coach_unavailable():
    return jsonify({"error": "coach_unavailable"}), 502


def _bad_request(detail: str):
    return jsonify({"error": "bad_request", "detail": detail}), 400


# ---------------------------------------------------------------------------
# POST /api/coach/explain
# ---------------------------------------------------------------------------

@coach_bp.post("/explain")
def coach_explain():
    """Explain a chess move using the configured LLM provider.

    Request JSON:
        {
          "fen": "<FEN before move>",
          "played_move": "f7f6",
          "best_move": "d7d5",
          "cp_loss": 180,
          "classification": "blunder",
          "side": "black",
          "session_id": "abc123"   ← optional
        }

    Response 200:
        { "explanation": "...", "concept_label": "King safety" }

    Response 400:
        Missing or invalid required fields.

    Response 502:
        LLM provider error → { "error": "coach_unavailable" }
    """
    body = request.get_json(silent=True)
    if not body:
        return _bad_request("Request body must be JSON.")

    # Validate required fields.
    required = ("fen", "played_move", "best_move", "cp_loss", "classification", "side")
    missing = [f for f in required if f not in body]
    if missing:
        return _bad_request(f"Missing required field(s): {', '.join(missing)}.")

    fen: str = body["fen"]
    played_move: str = body["played_move"]
    best_move: str = body["best_move"]
    classification: str = body["classification"]
    side: str = body["side"]
    session_id: str | None = body.get("session_id")

    try:
        cp_loss = int(body["cp_loss"])
    except (TypeError, ValueError):
        return _bad_request("'cp_loss' must be an integer.")

    # Build the prompt (REQ-CB-02 — never hardcoded in route handler).
    prompt = build_prompt(
        fen=fen,
        played_move=played_move,
        best_move=best_move,
        cp_loss=cp_loss,
        classification=classification,
        side=side,
    )

    # Call the provider — route code is agnostic of which provider is active.
    try:
        provider = get_provider()
        explanation = provider.explain(prompt)
    except CoachProviderError:
        # REQ-CB-06: never leak raw LLM errors; always return 502.
        return _coach_unavailable()

    concept_label = _parse_concept(explanation)

    # REQ-CB-07: persist to session store if a session_id was provided.
    if session_id:
        _SESSION_STORE[session_id].append(
            {
                "move": played_move,
                "cp_loss": cp_loss,
                "classification": classification,
                "explanation": explanation,
                "concept_label": concept_label,
            }
        )

    return jsonify({"explanation": explanation, "concept_label": concept_label})


# ---------------------------------------------------------------------------
# GET /api/coach/summary
# ---------------------------------------------------------------------------

@coach_bp.get("/summary")
def coach_summary():
    """Return an aggregated coaching summary for a session.

    Query params:
        session_id=<str>   ← required

    Response 200:
        {
          "blunders": 2,
          "mistakes": 1,
          "inaccuracies": 3,
          "top_blunders": [ { "move": "f7f6", "cp_loss": 180, "explanation": "..." } ],
          "recommended_theme": "King safety"
        }

    Unknown session_id → all counts zero, empty lists.
    """
    session_id = request.args.get("session_id", "").strip()

    records = _SESSION_STORE.get(session_id, [])

    blunders = sum(1 for r in records if r["classification"] == "blunder")
    mistakes = sum(1 for r in records if r["classification"] == "mistake")
    inaccuracies = sum(1 for r in records if r["classification"] == "inaccuracy")

    # Top 3 blunders by cp_loss descending (all classifications, not only "blunder").
    sorted_records = sorted(records, key=lambda r: r["cp_loss"], reverse=True)
    top_blunders = [
        {"move": r["move"], "cp_loss": r["cp_loss"], "explanation": r["explanation"]}
        for r in sorted_records[:3]
    ]

    # Recommended theme: most common concept_label among the worst moves.
    # Fall back to the highest-severity move's concept, or a generic default.
    recommended_theme = _most_common_concept(records)

    return jsonify(
        {
            "blunders": blunders,
            "mistakes": mistakes,
            "inaccuracies": inaccuracies,
            "top_blunders": top_blunders,
            "recommended_theme": recommended_theme,
        }
    )


def _most_common_concept(records: list[dict[str, Any]]) -> str:
    """Return the most frequent concept_label, weighted by severity."""
    if not records:
        return "General improvement"

    # Count concept labels, weighting by severity so blunder concepts score higher.
    counts: dict[str, int] = defaultdict(int)
    for r in records:
        label = r.get("concept_label", "Chess fundamentals")
        weight = _SEVERITY.get(r["classification"], 0) + 1
        counts[label] += weight

    return max(counts, key=lambda k: counts[k])
