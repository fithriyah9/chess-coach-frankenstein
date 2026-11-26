Continue building "Chess Coach Frankenstein" (Flask skeleton + specs were created in Session 1).

In THIS session, implement ONLY the board-fen feature, following the spec in `.kiro/specs/board-fen.md` exactly:

1. Implement `POST /api/board/load` in the existing board blueprint (`app/routes/board.py`) per the spec's API contract:
   - Accept `{ "fen": "..." }`, including the `"startpos"` alias.
   - Validate with python-chess (already in requirements.txt): syntax, exactly one white king and one black king, legal field formats.
   - On success return 200 with `fen` (normalized), `pieces` (square/color/type), `legal_moves` (long-algebraic), `is_check`, `is_checkmate`, `is_stalemate`.
   - On invalid FEN return 400 with `{ "error": "invalid_fen", "detail": "<human-readable reason>" }`.
2. Frontend: in `templates/index.html` + `static/js/` + `static/css/`, add a FEN input field with a "Load" button and render the returned position as a visual 8x8 board (plain HTML/CSS grid with Unicode chess glyphs is fine — no external JS libraries). Show the error detail text when the API returns 400. Show check/checkmate/stalemate status when true.
3. Add a few pytest tests for the endpoint covering the spec's acceptance criteria (valid FEN, broken FEN, two white kings, "startpos", checkmate position) and run them.
4. Do NOT implement engine analysis, coach, or drills logic in this session. Stop after board-fen works and the tests pass, and summarize.
