"""Tests for POST /api/board/load — board-fen feature.

Covers all acceptance criteria from .kiro/specs/board-fen.md:
  AC-BF-01  Valid FEN → 200 with fen, pieces, legal_moves
  AC-BF-02  Syntactically broken FEN → 400 invalid_fen
  AC-BF-03  Two white kings → 400 with descriptive detail
  AC-BF-04  "startpos" alias → standard opening position
  AC-BF-06  Checkmate position → is_checkmate true, empty legal_moves
"""

import pytest
from app import create_app


@pytest.fixture()
def client():
    app = create_app({"TESTING": True})
    with app.test_client() as c:
        yield c


def post_fen(client, fen):
    return client.post(
        "/api/board/load",
        json={"fen": fen},
        content_type="application/json",
    )


# ── AC-BF-01: Valid FEN returns 200 with required fields ─────────────────────

def test_valid_fen_returns_200(client):
    """A well-formed FEN returns HTTP 200."""
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    res = post_fen(client, fen)
    assert res.status_code == 200


def test_valid_fen_response_has_required_keys(client):
    """200 response includes fen, pieces, legal_moves, is_check, is_checkmate, is_stalemate."""
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    data = post_fen(client, fen).get_json()
    for key in ("fen", "pieces", "legal_moves", "is_check", "is_checkmate", "is_stalemate"):
        assert key in data, f"Missing key: {key}"


def test_valid_fen_pieces_structure(client):
    """Each piece object has square, color ('white'/'black'), and type fields."""
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    data = post_fen(client, fen).get_json()
    assert len(data["pieces"]) > 0
    for piece in data["pieces"]:
        assert "square" in piece
        assert piece["color"] in ("white", "black")
        assert piece["type"] in ("pawn", "knight", "bishop", "rook", "queen", "king")


def test_valid_fen_legal_moves_long_algebraic(client):
    """Legal moves are in long-algebraic (UCI) format, e.g. 'e7e5'."""
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    data = post_fen(client, fen).get_json()
    assert len(data["legal_moves"]) > 0
    for move in data["legal_moves"]:
        # UCI move: 4 chars (normal) or 5 chars (promotion), letters+digits
        assert 4 <= len(move) <= 5, f"Unexpected move format: {move}"
        assert move[:2].isalnum() and move[2:4].isalnum()


# ── AC-BF-02: Syntactically broken FEN → 400 ─────────────────────────────────

def test_broken_fen_returns_400(client):
    """Garbage input returns HTTP 400."""
    res = post_fen(client, "not-a-fen-at-all")
    assert res.status_code == 400


def test_broken_fen_error_field(client):
    """400 body has error == 'invalid_fen'."""
    data = post_fen(client, "???").get_json()
    assert data["error"] == "invalid_fen"
    assert "detail" in data


def test_wrong_field_count_returns_400(client):
    """FEN with wrong number of fields returns 400."""
    # 3 fields instead of 6
    res = post_fen(client, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ")
    assert res.status_code == 400


def test_missing_fen_key_returns_400(client):
    """Request body without 'fen' key returns 400."""
    res = client.post("/api/board/load", json={"position": "startpos"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_fen"


# ── AC-BF-03: Two white kings → 400 with descriptive detail ──────────────────

def test_two_white_kings_returns_400(client):
    """FEN with two white kings returns 400."""
    # Replace the black queen with a white king.
    # 8/8/8/8/8/8/8/KKKKKKKK-style but valid piece placement
    fen = "rnbKkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    res = post_fen(client, fen)
    assert res.status_code == 400


def test_two_white_kings_detail_mentions_king(client):
    """The detail string mentions 'king'."""
    fen = "rnbKkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    data = post_fen(client, fen).get_json()
    assert data["error"] == "invalid_fen"
    assert "king" in data["detail"].lower()


def test_no_black_king_returns_400(client):
    """FEN missing the black king returns 400."""
    # Replace black king with black queen.
    fen = "rnbqqbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ - 0 1"
    res = post_fen(client, fen)
    assert res.status_code == 400


# ── AC-BF-04: "startpos" alias ───────────────────────────────────────────────

def test_startpos_alias_returns_200(client):
    """'startpos' is accepted as a valid FEN alias."""
    res = post_fen(client, "startpos")
    assert res.status_code == 200


def test_startpos_has_32_pieces(client):
    """Starting position has exactly 32 pieces."""
    data = post_fen(client, "startpos").get_json()
    assert len(data["pieces"]) == 32


def test_startpos_legal_move_count(client):
    """Starting position has exactly 20 legal moves."""
    data = post_fen(client, "startpos").get_json()
    assert len(data["legal_moves"]) == 20


def test_startpos_not_in_check(client):
    """Starting position has no check/checkmate/stalemate."""
    data = post_fen(client, "startpos").get_json()
    assert data["is_check"] is False
    assert data["is_checkmate"] is False
    assert data["is_stalemate"] is False


# ── AC-BF-06: Checkmate position ─────────────────────────────────────────────

# Fool's Mate — the fastest checkmate.
FOOLS_MATE = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"

def test_checkmate_returns_200(client):
    """A checkmate position still returns HTTP 200 (the FEN itself is valid)."""
    res = post_fen(client, FOOLS_MATE)
    assert res.status_code == 200


def test_checkmate_flag_is_true(client):
    """is_checkmate is true for Fool's Mate."""
    data = post_fen(client, FOOLS_MATE).get_json()
    assert data["is_checkmate"] is True


def test_checkmate_legal_moves_empty(client):
    """A checkmate position has no legal moves."""
    data = post_fen(client, FOOLS_MATE).get_json()
    assert data["legal_moves"] == []


def test_checkmate_is_check_also_true(client):
    """Checkmate implies is_check is also true."""
    data = post_fen(client, FOOLS_MATE).get_json()
    assert data["is_check"] is True
