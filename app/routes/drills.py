"""Drills blueprint — targeted practice positions.

Endpoints:
    POST /api/drills/generate  — generate a drill from a concept label
    GET  /api/drills/next      — next unseen drill in the session
    POST /api/drills/submit    — submit a drill answer and receive feedback

Session tracking is kept in a simple in-memory dict keyed by session_id.
Session state per session_id:
    {
        "presented": [drill_id, ...],      # ordered, no repeats
        "correct_first": {drill_id: bool}, # first-attempt result per drill
        "score": {"correct": int, "total": int}
    }
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

from flask import Blueprint, jsonify, request

drills_bp = Blueprint("drills", __name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DIFFICULTY_ORDER = {"beginner": 0, "intermediate": 1, "advanced": 2}

VALID_CONCEPTS = {
    "King safety",
    "Tactical fork",
    "Pin and skewer",
    "Passed pawn",
    "Back-rank weakness",
}

# ---------------------------------------------------------------------------
# Drill library — loaded once at import time
# ---------------------------------------------------------------------------

_LIBRARY_PATH = Path(__file__).resolve().parents[2] / "engine" / "drill_library.json"


def _load_library() -> list[dict[str, Any]]:
    with open(_LIBRARY_PATH, encoding="utf-8") as fh:
        return json.load(fh)


DRILL_LIBRARY: list[dict[str, Any]] = _load_library()
# Fast lookup by id
DRILL_BY_ID: dict[str, dict[str, Any]] = {d["id"]: d for d in DRILL_LIBRARY}

# ---------------------------------------------------------------------------
# In-memory session store
# ---------------------------------------------------------------------------

# sessions[session_id] = {
#     "presented": [drill_id, ...],
#     "correct_first": {drill_id: bool},
#     "score": {"correct": int, "total": int},
# }
_sessions: dict[str, dict[str, Any]] = {}


def _get_or_create_session(session_id: str | None) -> tuple[str, dict[str, Any]]:
    """Return (session_id, session_state), creating a new session if needed."""
    if not session_id or session_id not in _sessions:
        session_id = str(uuid.uuid4())
        _sessions[session_id] = {
            "presented": [],
            "correct_first": {},
            "score": {"correct": 0, "total": 0},
        }
    return session_id, _sessions[session_id]


# ---------------------------------------------------------------------------
# Helper: pick an unseen drill
# ---------------------------------------------------------------------------

def _pick_drill(
    concept: str,
    difficulty: str | None,
    seen_ids: list[str],
) -> dict[str, Any] | None:
    """
    Return one unseen drill for *concept* at or below *difficulty*.

    Difficulty filter: beginner ≤ intermediate ≤ advanced.
    If *difficulty* is None, all difficulties are eligible (beginner-friendly
    default per REQ-DR-06 means we start with beginner but allow any).
    """
    max_level = DIFFICULTY_ORDER.get(difficulty, 2) if difficulty else 2

    candidates = [
        d for d in DRILL_LIBRARY
        if d["concept"] == concept
        and DIFFICULTY_ORDER.get(d["difficulty"], 0) <= max_level
        and d["id"] not in seen_ids
    ]

    if not candidates:
        return None

    # Prefer lower difficulty first to give a smooth ramp
    candidates.sort(key=lambda d: DIFFICULTY_ORDER.get(d["difficulty"], 0))
    return candidates[0]


def _drill_public(drill: dict[str, Any]) -> dict[str, Any]:
    """Return the public-safe drill dict (never leaks correct_moves)."""
    return {
        "drill_id": drill["id"],
        "fen": drill["fen"],
        "concept": drill["concept"],
        "difficulty": drill["difficulty"],
        "instruction": drill["instruction"],
    }


# ---------------------------------------------------------------------------
# POST /api/drills/generate
# ---------------------------------------------------------------------------

@drills_bp.route("/generate", methods=["POST"])
def generate():
    """
    Request body: { "concept_label": str, "difficulty"?: str, "session_id"?: str }
    Response 200: { drill_id, fen, concept, difficulty, instruction, session_id }
    Response 404: { error, detail } — unknown concept or concept exhausted
    """
    body = request.get_json(silent=True) or {}

    concept = body.get("concept_label", "").strip()
    difficulty = body.get("difficulty") or None
    client_session_id = body.get("session_id") or None

    if concept not in VALID_CONCEPTS:
        return jsonify({"error": "unknown_concept", "detail": f"Unknown concept: {concept!r}. Valid concepts: {sorted(VALID_CONCEPTS)}"}), 404

    session_id, session = _get_or_create_session(client_session_id)

    drill = _pick_drill(concept, difficulty, session["presented"])
    if drill is None:
        return jsonify({
            "error": "concept_exhausted",
            "detail": f"All drills for concept {concept!r} have been presented in this session.",
        }), 404

    # Record as presented
    session["presented"].append(drill["id"])
    session["score"]["total"] += 1

    result = _drill_public(drill)
    result["session_id"] = session_id
    return jsonify(result), 200


# ---------------------------------------------------------------------------
# GET /api/drills/next
# ---------------------------------------------------------------------------

@drills_bp.route("/next", methods=["GET"])
def next_drill():
    """
    Query params: session_id, concept_label, difficulty (all optional)
    Response 200: { drill_id, fen, concept, difficulty, instruction, session_id }
    Response 404: concept unknown or exhausted
    """
    concept = (request.args.get("concept_label") or "").strip()
    difficulty = request.args.get("difficulty") or None
    client_session_id = request.args.get("session_id") or None

    if concept not in VALID_CONCEPTS:
        return jsonify({"error": "unknown_concept", "detail": f"Unknown concept: {concept!r}. Valid concepts: {sorted(VALID_CONCEPTS)}"}), 404

    session_id, session = _get_or_create_session(client_session_id)

    drill = _pick_drill(concept, difficulty, session["presented"])
    if drill is None:
        return jsonify({
            "error": "concept_exhausted",
            "detail": f"All drills for concept {concept!r} have been presented in this session.",
        }), 404

    session["presented"].append(drill["id"])
    session["score"]["total"] += 1

    result = _drill_public(drill)
    result["session_id"] = session_id
    return jsonify(result), 200


# ---------------------------------------------------------------------------
# POST /api/drills/submit
# ---------------------------------------------------------------------------

@drills_bp.route("/submit", methods=["POST"])
def submit():
    """
    Request body: { "drill_id": str, "played_move": str, "session_id"?: str }

    Response 200 (correct):
        { correct: true, message, session_score: {correct, total} }

    Response 200 (incorrect):
        { correct: false, correct_move, explanation, session_score }

    Response 404: unknown drill_id
    """
    body = request.get_json(silent=True) or {}

    drill_id = (body.get("drill_id") or "").strip()
    played_move = (body.get("played_move") or "").strip().lower()
    client_session_id = body.get("session_id") or None

    if drill_id not in DRILL_BY_ID:
        return jsonify({"error": "unknown_drill", "detail": f"No drill with id {drill_id!r}."}), 404

    drill = DRILL_BY_ID[drill_id]
    # Normalize accepted moves to lower-case for comparison
    correct_moves = [m.lower() for m in drill["correct_moves"]]
    is_correct = played_move in correct_moves

    session_id, session = _get_or_create_session(client_session_id)

    # Only score first attempt per drill
    if drill_id not in session["correct_first"]:
        session["correct_first"][drill_id] = is_correct
        if is_correct:
            session["score"]["correct"] += 1
        # Ensure the total count is in sync (submit can be called without generate/next)
        if drill_id not in session["presented"]:
            session["presented"].append(drill_id)
            session["score"]["total"] += 1

    score = dict(session["score"])

    if is_correct:
        return jsonify({
            "correct": True,
            "message": f"Correct! {drill['explanation']}",
            "session_score": score,
        }), 200
    else:
        return jsonify({
            "correct": False,
            "correct_move": drill["correct_moves"][0],
            "explanation": drill["explanation"],
            "session_score": score,
        }), 200
