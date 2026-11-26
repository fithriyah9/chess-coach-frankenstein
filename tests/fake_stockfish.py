#!/usr/bin/env python3
"""Fake UCI engine for testing chess-coach-frankenstein.

Speaks the minimum UCI protocol subset that chess.engine.SimpleEngine needs:
  - Handshake: uci → id name + uciok; isready → readyok
  - Commands: ucinewgame, setoption (ignored), position fen [moves ...],
              position startpos [moves ...], go depth N, quit

Uses python-chess for board tracking so bestmove is always a legal move.

Scoring is deterministic and position-aware so the test suite can rely on
exact return values:

  STARTPOS_FEN          → cp +20, bestmove e2e4
  FOOLS_MATE_PRE_FEN    → mate 1, bestmove d8h4 (Qh4#)
  MATE_IN_1_FEN         → mate 1, bestmove h5f7 (Qxf7#)
  checkmate position    → mate 0 (Black wins) / mate -0, bestmove (none)
  generic position      → cp based on material count, first legal move

This script is run via the venv Python interpreter in tests (not system Python),
so python-chess is available.
"""

import re
import sys

import chess

# ---------------------------------------------------------------------------
# Well-known positions (first 4 FEN fields — canonical as python-chess emits them)
# ---------------------------------------------------------------------------

# Note: python-chess normalises en-passant squares away if no pawn can actually
# capture, so we match against the canonical form board.fen() produces.

STARTPOS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"

# After 1.f3 e5 2.g4 — Black to move with mate in 1 (Qh4#)
# python-chess strips the g3 ep square because no black pawn is on f4/h4.
FOOLS_MATE_PRE_FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq -"

# Scholar's mate setup: after 1.e4 e5 2.Bc4 Nc6 3.Qh5 Nf6?? — White plays Qxf7#
MATE_IN_1_FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq -"


def _fen_key(board: chess.Board) -> str:
    """Return the first 4 fields of a FEN for position matching."""
    return " ".join(board.fen().split()[:4])


def _material_score(board: chess.Board) -> int:
    """Centipawn material balance from White's perspective."""
    values = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
              chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
    score = 0
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece is None:
            continue
        v = values[piece.piece_type]
        score += v if piece.color == chess.WHITE else -v
    return score


def _score_and_bestmove(board: chess.Board):
    """Return (score_type, score_value, bestmove_uci) from side-to-move POV.

    score_type: 'cp' or 'mate'
    score_value: centipawns (positive = good for mover) or mate N
    bestmove_uci: legal UCI string, or '0000' if no legal moves
    """
    # Check for no legal moves (checkmate or stalemate)
    legal = list(board.legal_moves)
    if not legal:
        if board.is_checkmate():
            # Current side is checkmated — return mate 0 (or small negative)
            return 'mate', 0, '0000'
        # Stalemate
        return 'cp', 0, '0000'

    key = _fen_key(board)

    if key == STARTPOS_FEN:
        return 'cp', 20, 'e2e4'

    if key == FOOLS_MATE_PRE_FEN:
        return 'mate', 1, 'd8h4'

    if key == MATE_IN_1_FEN:
        return 'mate', 1, 'h5f7'

    # Generic: material-based score, first legal move as best
    material_white = _material_score(board)
    if board.turn == chess.WHITE:
        score_cp = material_white
    else:
        score_cp = -material_white  # positive = good for current player (Black)

    # Pick the first legal move sorted by UCI string for determinism
    best = min(legal, key=lambda m: m.uci())
    return 'cp', score_cp, best.uci()


# ---------------------------------------------------------------------------
# UCI engine main loop
# ---------------------------------------------------------------------------

def run():
    board = chess.Board()  # default starting position

    def send(line):
        sys.stdout.write(line + '\n')
        sys.stdout.flush()

    for raw_line in sys.stdin:
        cmd = raw_line.rstrip('\r\n').strip()
        if not cmd:
            continue

        if cmd == 'uci':
            send('id name FakeStockfish 1')
            send('id author TestSuite')
            send('uciok')

        elif cmd == 'isready':
            send('readyok')

        elif cmd == 'ucinewgame':
            board = chess.Board()

        elif cmd.startswith('setoption'):
            pass  # ignore

        elif cmd.startswith('position'):
            rest = cmd[len('position'):].strip()
            if rest.startswith('startpos'):
                board = chess.Board()  # standard starting position
                moves_part = rest[len('startpos'):].strip()
            elif rest.startswith('fen'):
                rest = rest[3:].strip()
                m = re.search(r'\bmoves\b', rest)
                if m:
                    fen_str = rest[:m.start()].strip()
                    moves_part = rest[m.start():].strip()
                else:
                    fen_str = rest.strip()
                    moves_part = ''
                try:
                    board = chess.Board(fen_str)
                except Exception:
                    board = chess.Board()
                    moves_part = ''
            else:
                continue

            if moves_part.startswith('moves'):
                for uci in moves_part[len('moves'):].strip().split():
                    try:
                        board.push_uci(uci)
                    except Exception:
                        pass

        elif cmd.startswith('go'):
            # Parse depth
            depth = 1
            m = re.search(r'\bdepth\s+(\d+)', cmd)
            if m:
                depth = int(m.group(1))

            score_type, score_val, best_move = _score_and_bestmove(board)

            for d in range(1, depth + 1):
                if score_type == 'mate':
                    send(f'info depth {d} seldepth {d} score mate {score_val} '
                         f'nodes 1 nps 1000 pv {best_move}')
                else:
                    send(f'info depth {d} seldepth {d} score cp {score_val} '
                         f'nodes 1 nps 1000 pv {best_move}')

            send(f'bestmove {best_move}')

        elif cmd == 'quit':
            break
        # else: unknown command, ignore


if __name__ == '__main__':
    run()
