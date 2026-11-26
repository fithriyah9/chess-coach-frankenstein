"""Board blueprint — FEN loading and position validation.

Endpoints:
    POST /api/board/load     Load a position from a FEN string
    GET  /api/board/status   Return the current board state (future)
"""

import chess
from flask import Blueprint, jsonify, request

board_bp = Blueprint("board", __name__)

# Maps python-chess piece type constants to human-readable names.
_PIECE_TYPE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

# Standard starting position FEN.
_STARTPOS_FEN = chess.STARTING_FEN


def _invalid(detail: str):
    """Return a 400 JSON response for an invalid FEN."""
    return jsonify({"error": "invalid_fen", "detail": detail}), 400


def _parse_and_validate(fen: str):
    """
    Parse and validate a FEN string.

    Returns (chess.Board, None) on success or (None, error_detail_str) on
    failure.  Accepts full FEN (6 fields), position-only FEN (1 field), and
    the "startpos" alias.
    """
    if not isinstance(fen, str):
        return None, "FEN must be a string."

    raw = fen.strip()

    # Handle the special alias.
    if raw == "startpos":
        raw = _STARTPOS_FEN

    # Determine whether this looks like a position-only FEN (no spaces).
    fields = raw.split()
    if len(fields) == 1:
        # Position-only: append defaults for the other 5 fields so python-chess
        # can parse it.
        raw = f"{fields[0]} w - - 0 1"
        fields = raw.split()

    if len(fields) != 6:
        return (
            None,
            f"FEN must have 1 (position only) or 6 fields, got {len(fields)}.",
        )

    # Attempt to construct a Board; python-chess raises ValueError on bad FENs.
    try:
        board = chess.Board(raw)
    except ValueError as exc:
        return None, f"Malformed FEN: {exc}"

    # Semantic check: exactly one white king and one black king.
    white_kings = len(board.pieces(chess.KING, chess.WHITE))
    black_kings = len(board.pieces(chess.KING, chess.BLACK))

    if white_kings != 1:
        return (
            None,
            f"Position must have exactly one white king; found {white_kings}.",
        )
    if black_kings != 1:
        return (
            None,
            f"Position must have exactly one black king; found {black_kings}.",
        )

    return board, None


@board_bp.post("/load")
def load_board():
    """POST /api/board/load — validate a FEN and return the board state."""
    body = request.get_json(silent=True)
    if not body or "fen" not in body:
        return _invalid("Request body must be JSON with a 'fen' field.")

    board, error = _parse_and_validate(body["fen"])
    if error:
        return _invalid(error)

    # Build the flat piece list.
    pieces = []
    for square, piece in board.piece_map().items():
        pieces.append(
            {
                "square": chess.square_name(square),
                "color": "white" if piece.color == chess.WHITE else "black",
                "type": _PIECE_TYPE_NAMES[piece.piece_type],
            }
        )
    # Sort for deterministic output: a1 → h8 order.
    pieces.sort(key=lambda p: chess.parse_square(p["square"]))

    # Legal moves in long-algebraic notation (e.g. "e2e4", "e1g1" for castling).
    legal_moves = [move.uci() for move in board.legal_moves]
    legal_moves.sort()

    return jsonify(
        {
            "fen": board.fen(),
            "pieces": pieces,
            "legal_moves": legal_moves,
            "is_check": board.is_check(),
            "is_checkmate": board.is_checkmate(),
            "is_stalemate": board.is_stalemate(),
        }
    )
