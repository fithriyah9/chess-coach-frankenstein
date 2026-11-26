# engine/

This folder contains the analysis brain for Chess Coach Frankenstein.

## Planned modules

| File | Responsibility |
|------|----------------|
| `stockfish_bridge.py` | Spawn Stockfish subprocess via UCI protocol; send positions, read `info` lines |
| `evaluator.py` | Parse centipawn scores and mate distances into human-friendly numbers |
| `move_scorer.py` | Classify a played move relative to the engine's best: blunder / mistake / inaccuracy / good |

## Engine dependency

The app delegates heavy computation to [Stockfish](https://stockfishchess.org/).
The `chess` Python library handles FEN parsing, move generation, and board
representation so the bridge only needs to speak UCI.

```
Player move → python-chess validates move
           → Stockfish evaluates position before/after
           → move_scorer classifies the delta
           → coach layer explains the blunder
```

## Not implemented yet

Feature work is tracked in `/.kiro/specs/engine-bridge.md`.
