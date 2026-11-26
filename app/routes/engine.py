"""Engine blueprint — chess engine bridge via UCI.

Endpoints:
    GET  /api/engine/health    Report whether the engine binary is available
    POST /api/engine/analyze   Run engine analysis on a FEN position
    POST /api/engine/compare   Compare a played move against the engine's best
"""

import chess
from flask import Blueprint, jsonify, request

from engine.stockfish_bridge import (
    EngineUnavailableError,
    analyse,
    compare,
    health,
)

engine_bp = Blueprint("engine", __name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _engine_unavailable():
    """Return a 503 JSON response indicating the engine is not available."""
    return (
        jsonify({"error": "engine_unavailable", "detail": "Stockfish engine is not accessible."}),
        503,
    )


def _bad_request(detail: str):
    return jsonify({"error": "bad_request", "detail": detail}), 400


def _evaluation_to_dict(ev) -> dict:
    return {"type": ev.type, "value": ev.value}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@engine_bp.get("/health")
def engine_health():
    """GET /api/engine/health — report engine availability and version."""
    result = health()
    return jsonify(
        {
            "engine": result.engine,
            "available": result.available,
            "version": result.version,
        }
    )


@engine_bp.post("/analyze")
def engine_analyze():
    """POST /api/engine/analyze — analyse a position.

    Request JSON:
        { "fen": "<FEN>", "depth": <int, optional> }

    Response 200:
        { "best_move": "e2e4", "evaluation": {"type": "cp", "value": 32}, "depth": 15 }

    Response 400:
        Invalid FEN or missing required field.

    Response 503:
        Engine binary unavailable.
    """
    body = request.get_json(silent=True)
    if not body or "fen" not in body:
        return _bad_request("Request body must be JSON with a 'fen' field.")

    fen = body["fen"]
    depth = body.get("depth")
    if depth is not None:
        try:
            depth = int(depth)
        except (TypeError, ValueError):
            return _bad_request("'depth' must be an integer.")

    # Validate FEN before touching the engine.
    try:
        chess.Board(fen)
    except ValueError as exc:
        return _bad_request(f"Invalid FEN: {exc}")

    try:
        result = analyse(fen, depth)
    except EngineUnavailableError:
        return _engine_unavailable()
    except ValueError as exc:
        return _bad_request(str(exc))

    return jsonify(
        {
            "best_move": result.best_move,
            "evaluation": _evaluation_to_dict(result.evaluation),
            "depth": result.depth,
        }
    )


@engine_bp.post("/compare")
def engine_compare():
    """POST /api/engine/compare — compare a played move against the best.

    Request JSON:
        { "fen": "<FEN>", "played_move": "f7f6" }

    Response 200:
        {
          "played_move": "f7f6",
          "best_move": "d7d5",
          "eval_before": {"type": "cp", "value": 0},
          "eval_after":  {"type": "cp", "value": -180},
          "cp_loss": 180,
          "classification": "blunder"
        }

    Response 400:
        Invalid FEN, missing fields, or illegal move.

    Response 503:
        Engine binary unavailable.
    """
    body = request.get_json(silent=True)
    if not body:
        return _bad_request("Request body must be JSON.")
    if "fen" not in body:
        return _bad_request("Missing required field: 'fen'.")
    if "played_move" not in body:
        return _bad_request("Missing required field: 'played_move'.")

    fen = body["fen"]
    played_move = body["played_move"]

    # Validate FEN.
    try:
        board = chess.Board(fen)
    except ValueError as exc:
        return _bad_request(f"Invalid FEN: {exc}")

    # Validate the move is legal.
    try:
        move_obj = chess.Move.from_uci(played_move)
    except ValueError:
        return _bad_request(f"Malformed move: '{played_move}'.")

    if move_obj not in board.legal_moves:
        return _bad_request(f"Illegal move '{played_move}' in position.")

    try:
        result = compare(fen, played_move)
    except EngineUnavailableError:
        return _engine_unavailable()
    except ValueError as exc:
        return _bad_request(str(exc))

    return jsonify(
        {
            "played_move": result.played_move,
            "best_move": result.best_move,
            "eval_before": _evaluation_to_dict(result.eval_before),
            "eval_after": _evaluation_to_dict(result.eval_after),
            "cp_loss": result.cp_loss,
            "classification": result.classification,
        }
    )
