"""engine/ — Python chess engine bridge.

This package will wrap the `chess` library and the Stockfish UCI binary to
provide evaluation, best-move search, and position comparison.

Planned modules:
    engine/stockfish_bridge.py  — spawn and communicate with Stockfish via UCI
    engine/evaluator.py         — centipawn evaluation helpers
    engine/move_scorer.py       — classify moves (blunder / mistake / good)
"""
