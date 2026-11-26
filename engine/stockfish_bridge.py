"""engine/stockfish_bridge.py — chess engine bridge via UCI protocol.

Wraps chess.engine.SimpleEngine (python-chess) so the Flask routes can spawn
a fresh Stockfish subprocess for every request.  One subprocess per request
satisfies REQ-EB-06 (concurrency safety) without shared state.

Environment variables consumed:
    STOCKFISH_PATH  — absolute or relative path to the UCI binary (required)
    ENGINE_DEPTH    — default search depth, integer (default 15)

Public API:
    analyse(fen, depth)       → AnalysisResult
    compare(fen, played_move, depth) → CompareResult
    health()                  → HealthResult
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal

import chess
import chess.engine


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def _engine_path() -> str:
    return os.environ.get("STOCKFISH_PATH", "")


def _default_depth() -> int:
    try:
        return int(os.environ.get("ENGINE_DEPTH", "15"))
    except ValueError:
        return 15


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass
class Evaluation:
    """Centipawn or mate score from the perspective of the side to move."""
    type: Literal["cp", "mate"]
    value: int


@dataclass
class AnalysisResult:
    best_move: str
    evaluation: Evaluation
    depth: int


@dataclass
class CompareResult:
    played_move: str
    best_move: str
    eval_before: Evaluation
    eval_after: Evaluation
    cp_loss: int
    classification: str


@dataclass
class HealthResult:
    engine: str = "stockfish"
    available: bool = False
    version: str = ""


# ---------------------------------------------------------------------------
# Score helpers
# ---------------------------------------------------------------------------

# A large centipawn value used when converting a mate score to centipawns so
# that "missing mate is a blunder" (Δcp will exceed 150).
_MATE_CP = 10_000


def _pov_score_to_evaluation(pov_score: chess.engine.PovScore, turn: chess.Color) -> Evaluation:
    """Convert a PovScore to an Evaluation normalised to the side-to-move.

    chess.engine returns PovScore objects where the score is already from the
    point of view of the side to move (pov_score.turn == turn at analysis time),
    but we always normalise to white's absolute perspective for cp_loss maths
    in compare().  This function keeps the perspective consistent:

        • For the /analyze endpoint we just return the pov value directly.
        • The cp_loss calculation uses _score_from_white() instead.
    """
    score = pov_score.pov(turn)  # Score object, side-to-move POV
    if score.is_mate():
        return Evaluation(type="mate", value=score.mate())  # type: ignore[arg-type]
    return Evaluation(type="cp", value=score.score())  # type: ignore[arg-type]


def _score_from_white(pov_score: chess.engine.PovScore) -> int:
    """Return a centipawn integer from White's absolute perspective.

    Mate scores are converted to ±10 000 so that "missing mate" always
    produces cp_loss > 150 and is classified as a blunder.

    Mate(N) from White's POV:
      N > 0 → White mates in N (White winning)   → +10_000
      N == 0 → White just delivered checkmate     → +10_000  (White won)
      N < 0 → Black mates White in |N|            → -10_000
    """
    white_score = pov_score.pov(chess.WHITE)
    if white_score.is_mate():
        m = white_score.mate()
        # m >= 0: White wins (mate delivered or White to mate); m < 0: Black wins
        return _MATE_CP if (m is not None and m >= 0) else -_MATE_CP
    return white_score.score()  # type: ignore[return-value]


def _classify(cp_loss: int) -> str:
    """Classify a move by centipawn loss using spec REQ-EB-03 thresholds."""
    if cp_loss <= 10:
        return "best"
    if cp_loss <= 50:
        return "inaccuracy"
    if cp_loss <= 150:
        return "mistake"
    return "blunder"


# ---------------------------------------------------------------------------
# Engine operations
# ---------------------------------------------------------------------------

def _open_engine() -> chess.engine.SimpleEngine:
    """Open a new engine subprocess.  Caller must call .quit() when done.

    Raises:
        EngineUnavailableError: if STOCKFISH_PATH is unset or the binary
            cannot be executed (FileNotFoundError, PermissionError, etc.).
    """
    path = _engine_path()
    if not path:
        raise EngineUnavailableError("STOCKFISH_PATH environment variable is not set.")
    try:
        return chess.engine.SimpleEngine.popen_uci(path)
    except (FileNotFoundError, PermissionError, OSError) as exc:
        raise EngineUnavailableError(f"Cannot open engine at {path!r}: {exc}") from exc
    except Exception as exc:
        raise EngineUnavailableError(f"Engine failed to start: {exc}") from exc


class EngineUnavailableError(RuntimeError):
    """Raised when the engine binary cannot be spawned."""


def analyse(fen: str, depth: int | None = None) -> AnalysisResult:
    """Analyse a position and return the best move + evaluation.

    Spawns a fresh subprocess, runs the analysis, and quits the subprocess.
    Thread-safe because no state is shared between calls (REQ-EB-06).

    Args:
        fen:   A valid FEN string.
        depth: Search depth (falls back to ENGINE_DEPTH env var, then 15).

    Returns:
        AnalysisResult with best_move, evaluation, and depth used.

    Raises:
        EngineUnavailableError: if the binary cannot be opened.
        ValueError: if the FEN is invalid.
    """
    if depth is None:
        depth = _default_depth()

    board = chess.Board(fen)
    engine = _open_engine()
    try:
        info = engine.analyse(board, chess.engine.Limit(depth=depth))
    finally:
        engine.quit()

    # Extract best move from the pv (first move in principal variation)
    pv = info.get("pv", [])
    best_move = pv[0].uci() if pv else ""

    pov_score: chess.engine.PovScore = info["score"]
    evaluation = _pov_score_to_evaluation(pov_score, board.turn)

    return AnalysisResult(best_move=best_move, evaluation=evaluation, depth=depth)


def compare(fen: str, played_move: str, depth: int | None = None) -> CompareResult:
    """Compare a played move against the engine's best move.

    Steps:
      1. Evaluate the starting position → eval_before / best_move.
      2. Push the played move and evaluate the resulting position → eval_after.
      3. Compute cp_loss in centipawns from White's perspective (always ≥ 0).
      4. Classify the move.

    cp_loss is defined as (best_white_score − after_white_score), clamped to 0
    so it is never negative.  Mate scores use ±10 000 as proxies.

    Raises:
        EngineUnavailableError: if the binary cannot be opened.
        ValueError: if the FEN or move is invalid.
    """
    if depth is None:
        depth = _default_depth()

    board_before = chess.Board(fen)

    # -- Evaluate before -------------------------------------------------
    engine = _open_engine()
    try:
        info_before = engine.analyse(board_before, chess.engine.Limit(depth=depth))
    finally:
        engine.quit()

    pv = info_before.get("pv", [])
    best_move_obj = pv[0] if pv else None
    best_move_str = best_move_obj.uci() if best_move_obj else ""
    pov_before: chess.engine.PovScore = info_before["score"]
    eval_before = _pov_score_to_evaluation(pov_before, board_before.turn)
    white_before = _score_from_white(pov_before)

    # -- Apply the played move and evaluate after ------------------------
    board_after = board_before.copy()
    move_obj = board_after.push_uci(played_move)  # raises ValueError if illegal

    engine2 = _open_engine()
    try:
        info_after = engine2.analyse(board_after, chess.engine.Limit(depth=depth))
    finally:
        engine2.quit()

    pov_after: chess.engine.PovScore = info_after["score"]
    # eval_after is from the opponent's POV (it's their turn now), so we
    # normalise it to the original side's perspective for display.
    eval_after = _pov_score_to_evaluation(pov_after, board_before.turn)

    # White-perspective score after the move (after is opponent's POV — flip)
    white_after = _score_from_white(pov_after)

    # cp_loss = how much White lost (positive = bad for whoever moved).
    # If White moved: best - after (positive means move was worse than best).
    # If Black moved: after - best expressed from White's view is reversed.
    if board_before.turn == chess.WHITE:
        cp_loss_raw = white_before - white_after
    else:
        # Black moved: a larger (more positive) white_after is bad for Black.
        cp_loss_raw = white_after - white_before

    cp_loss = max(0, cp_loss_raw)

    # Special case: if a forced mate was available but the played move is
    # different, treat cp_loss as effectively infinite → always a blunder.
    # (The ±10_000 proxy already handles this numerically, but we set it
    # explicitly for clarity and to guard against edge-case rounding.)
    was_mate_available = pov_before.pov(board_before.turn).is_mate()
    if was_mate_available and best_move_str and best_move_str != played_move:
        cp_loss = _MATE_CP
        classification = "blunder"
    else:
        classification = _classify(cp_loss)

    return CompareResult(
        played_move=played_move,
        best_move=best_move_str,
        eval_before=eval_before,
        eval_after=eval_after,
        cp_loss=cp_loss,
        classification=classification,
    )


def health() -> HealthResult:
    """Check whether the engine binary is available and responding.

    Opens a subprocess, reads the engine name, and quits immediately.
    Returns HealthResult.available=False if anything fails.
    """
    try:
        engine = _open_engine()
        version = engine.id.get("name", "")
        engine.quit()
        return HealthResult(engine="stockfish", available=True, version=version)
    except Exception:
        return HealthResult(engine="stockfish", available=False, version="")
