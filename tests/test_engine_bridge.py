"""Tests for the engine-bridge feature.

Covers all acceptance criteria from .kiro/specs/engine-bridge.md:
  AC-EB-01  POST /api/engine/analyze returns best_move + evaluation for any legal position.
  AC-EB-02  A known blunder is classified as "blunder".
  AC-EB-03  A clearly best / good move has low Δcp classification.
  AC-EB-04  Missing a forced mate is classified as "blunder".
  AC-EB-05  Invalid STOCKFISH_PATH → health available:false + 503 on analysis endpoints.
  AC-EB-06  Two simultaneous /analyze requests don't corrupt each other's results.

The fake Stockfish engine lives at tests/fake_stockfish.py and is pointed to
via STOCKFISH_PATH in the test fixtures.
"""

import concurrent.futures
import os
import sys
import pathlib
import pytest

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

TESTS_DIR = pathlib.Path(__file__).parent
FAKE_ENGINE = str(TESTS_DIR / "fake_stockfish.py")

# FEN constants used in multiple tests
STARTPOS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# After 1.f3 e5 2.g4 — Black to move with Qh4# (mate in 1) available.
FOOLS_MATE_PRE_FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2"

# White-to-move position: Scholar's mate setup — Qxf7# (h5f7) is mate in 1.
MATE_IN_1_FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"


@pytest.fixture()
def client_with_engine(monkeypatch):
    """Flask test client with STOCKFISH_PATH pointed at the fake engine."""
    # The fake engine is a Python script; we need to call it via the current
    # interpreter so it has the venv's python-chess available — but actually
    # the fake engine uses NO external libraries.  We use sys.executable to
    # find Python and build a wrapper path: chess.engine.SimpleEngine.popen_uci
    # is called with the path.  On Linux a #! shebang + executable bit is enough,
    # but to be safe we wrap the path as `python3 script`.  The cleanest way is
    # to create a tiny shell wrapper or use a patched popen.
    #
    # chess.engine.SimpleEngine.popen_uci accepts a list (argv) or a string.
    # We pass [sys.executable, FAKE_ENGINE] via a monkeypatch on popen_uci.

    # Instead: set STOCKFISH_PATH to the fake script path and also monkey-patch
    # chess.engine.SimpleEngine.popen_uci to prepend sys.executable.
    import chess.engine as ce

    original_popen = ce.SimpleEngine.popen_uci

    def patched_popen(cmd, **kwargs):
        # cmd will be the value of STOCKFISH_PATH.
        # If it's the fake engine script, run it via the current interpreter.
        if isinstance(cmd, str) and cmd.endswith("fake_stockfish.py"):
            cmd = [sys.executable, cmd]
        return original_popen(cmd, **kwargs)

    monkeypatch.setattr(ce.SimpleEngine, "popen_uci", staticmethod(patched_popen))
    monkeypatch.setenv("STOCKFISH_PATH", FAKE_ENGINE)

    from app import create_app
    app = create_app({"TESTING": True})
    with app.test_client() as c:
        yield c


@pytest.fixture()
def client_no_engine(monkeypatch):
    """Flask test client with an invalid STOCKFISH_PATH (AC-EB-05)."""
    monkeypatch.setenv("STOCKFISH_PATH", "/nonexistent/stockfish_binary_xyz")
    from app import create_app
    app = create_app({"TESTING": True})
    with app.test_client() as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def analyze(client, fen, depth=3):
    return client.post("/api/engine/analyze", json={"fen": fen, "depth": depth})


def compare(client, fen, played_move, depth=3):
    return client.post(
        "/api/engine/compare", json={"fen": fen, "played_move": played_move, "depth": depth}
    )


def health(client):
    return client.get("/api/engine/health")


# ---------------------------------------------------------------------------
# AC-EB-01: analyze returns best_move + evaluation
# ---------------------------------------------------------------------------

class TestAnalyze:
    def test_200_status(self, client_with_engine):
        res = analyze(client_with_engine, STARTPOS_FEN)
        assert res.status_code == 200

    def test_response_has_required_keys(self, client_with_engine):
        data = analyze(client_with_engine, STARTPOS_FEN).get_json()
        assert "best_move" in data
        assert "evaluation" in data
        assert "depth" in data

    def test_evaluation_has_type_and_value(self, client_with_engine):
        data = analyze(client_with_engine, STARTPOS_FEN).get_json()
        ev = data["evaluation"]
        assert ev["type"] in ("cp", "mate")
        assert isinstance(ev["value"], int)

    def test_best_move_is_uci_string(self, client_with_engine):
        data = analyze(client_with_engine, STARTPOS_FEN).get_json()
        bm = data["best_move"]
        # UCI move is 4 or 5 chars: e.g. e2e4, e7e8q
        assert isinstance(bm, str)
        assert 4 <= len(bm) <= 5, f"Unexpected best_move format: {bm!r}"

    def test_depth_echoed_in_response(self, client_with_engine):
        data = analyze(client_with_engine, STARTPOS_FEN, depth=5).get_json()
        assert data["depth"] == 5

    def test_startpos_best_move_e2e4(self, client_with_engine):
        """Fake engine returns e2e4 for starting position."""
        data = analyze(client_with_engine, STARTPOS_FEN).get_json()
        assert data["best_move"] == "e2e4"

    def test_startpos_evaluation_cp_type(self, client_with_engine):
        data = analyze(client_with_engine, STARTPOS_FEN).get_json()
        assert data["evaluation"]["type"] == "cp"

    def test_missing_fen_returns_400(self, client_with_engine):
        res = client_with_engine.post("/api/engine/analyze", json={"depth": 3})
        assert res.status_code == 400

    def test_invalid_fen_returns_400(self, client_with_engine):
        res = analyze(client_with_engine, "this is not a fen at all")
        assert res.status_code == 400

    def test_invalid_depth_returns_400(self, client_with_engine):
        res = client_with_engine.post(
            "/api/engine/analyze", json={"fen": STARTPOS_FEN, "depth": "notanint"}
        )
        assert res.status_code == 400


# ---------------------------------------------------------------------------
# AC-EB-02: Known blunder is classified as "blunder"
# ---------------------------------------------------------------------------

class TestBlunderClassification:
    def test_fools_mate_move_is_blunder(self, client_with_engine):
        """In FOOLS_MATE_PRE_FEN, Black can mate with d8h4 (Qh4#).
        Playing any other move (e.g. a7a6) misses the mate → blunder.
        """
        # Black to move in this position, best move is d8h4 (checkmate).
        # Play a pawn move instead — misses forced mate → blunder.
        data = compare(client_with_engine, FOOLS_MATE_PRE_FEN, "a7a6").get_json()
        assert data["classification"] == "blunder"

    def test_blunder_cp_loss_gt_150(self, client_with_engine):
        """Blunder should have cp_loss > 150."""
        data = compare(client_with_engine, FOOLS_MATE_PRE_FEN, "a7a6").get_json()
        assert data["cp_loss"] > 150

    def test_blunder_cp_loss_non_negative(self, client_with_engine):
        """cp_loss must never be negative."""
        data = compare(client_with_engine, FOOLS_MATE_PRE_FEN, "a7a6").get_json()
        assert data["cp_loss"] >= 0


# ---------------------------------------------------------------------------
# AC-EB-03: Best / good move → low Δcp
# ---------------------------------------------------------------------------

class TestBestMoveClassification:
    def test_best_move_classification(self, client_with_engine):
        """Playing the engine's recommended move from starting position → 'best'."""
        # First, find the best move.
        analysis = analyze(client_with_engine, STARTPOS_FEN).get_json()
        best = analysis["best_move"]  # e2e4 from fake engine

        # Then compare it.
        data = compare(client_with_engine, STARTPOS_FEN, best).get_json()
        assert data["classification"] in ("best", "inaccuracy"), (
            f"Expected 'best' or 'inaccuracy' for the best move, got {data['classification']!r}"
        )

    def test_best_move_cp_loss_lte_50(self, client_with_engine):
        """The best move should have small cp_loss."""
        analysis = analyze(client_with_engine, STARTPOS_FEN).get_json()
        best = analysis["best_move"]
        data = compare(client_with_engine, STARTPOS_FEN, best).get_json()
        assert data["cp_loss"] <= 50

    def test_compare_response_has_required_keys(self, client_with_engine):
        analysis = analyze(client_with_engine, STARTPOS_FEN).get_json()
        best = analysis["best_move"]
        data = compare(client_with_engine, STARTPOS_FEN, best).get_json()
        for key in ("played_move", "best_move", "eval_before", "eval_after", "cp_loss", "classification"):
            assert key in data, f"Missing key: {key}"

    def test_compare_played_move_echoed(self, client_with_engine):
        data = compare(client_with_engine, STARTPOS_FEN, "e2e4").get_json()
        assert data["played_move"] == "e2e4"

    def test_compare_illegal_move_returns_400(self, client_with_engine):
        """Attempting an illegal move returns 400."""
        # a1a1 is not a legal move in the starting position.
        res = compare(client_with_engine, STARTPOS_FEN, "a1a1")
        assert res.status_code == 400

    def test_compare_malformed_move_returns_400(self, client_with_engine):
        res = compare(client_with_engine, STARTPOS_FEN, "notamove")
        assert res.status_code == 400


# ---------------------------------------------------------------------------
# AC-EB-04: Missing forced mate is classified as "blunder"
# ---------------------------------------------------------------------------

class TestMateDetection:
    def test_analyze_reports_mate_score(self, client_with_engine):
        """FOOLS_MATE_PRE_FEN should return a mate evaluation."""
        data = analyze(client_with_engine, FOOLS_MATE_PRE_FEN).get_json()
        assert data["evaluation"]["type"] == "mate"

    def test_analyze_mate_value_positive(self, client_with_engine):
        """Mate-in-1 available means mate value should be 1 (or positive)."""
        data = analyze(client_with_engine, FOOLS_MATE_PRE_FEN).get_json()
        assert data["evaluation"]["value"] == 1

    def test_missing_mate_is_blunder(self, client_with_engine):
        """In MATE_IN_1_FEN white can play Qxf7#.  Playing d2d3 instead is a blunder."""
        # Qxf7 = f3f7 in this position (from MATE_IN_1_FEN).
        # Playing d2d3 misses mate → blunder.
        data = compare(client_with_engine, MATE_IN_1_FEN, "d2d3").get_json()
        assert data["classification"] == "blunder"

    def test_playing_the_mate_move_is_best(self, client_with_engine):
        """Playing the actual mating move should be classified 'best'."""
        data = compare(client_with_engine, MATE_IN_1_FEN, "h5f7").get_json()
        assert data["classification"] == "best"


# ---------------------------------------------------------------------------
# AC-EB-05: Invalid STOCKFISH_PATH → health available:false + 503
# ---------------------------------------------------------------------------

class TestEngineUnavailable:
    def test_health_available_false(self, client_no_engine):
        data = health(client_no_engine).get_json()
        assert data["available"] is False
        assert data["engine"] == "stockfish"

    def test_health_returns_200_even_when_unavailable(self, client_no_engine):
        """Health endpoint always returns 200 — it reports availability, not error state."""
        res = health(client_no_engine)
        assert res.status_code == 200

    def test_analyze_returns_503_when_engine_unavailable(self, client_no_engine):
        res = analyze(client_no_engine, STARTPOS_FEN)
        assert res.status_code == 503

    def test_compare_returns_503_when_engine_unavailable(self, client_no_engine):
        res = compare(client_no_engine, STARTPOS_FEN, "e2e4")
        assert res.status_code == 503

    def test_503_has_error_field(self, client_no_engine):
        data = analyze(client_no_engine, STARTPOS_FEN).get_json()
        assert "error" in data
        assert data["error"] == "engine_unavailable"


# ---------------------------------------------------------------------------
# AC-EB-06: Two concurrent analyze calls don't corrupt each other
# ---------------------------------------------------------------------------

class TestConcurrency:
    def test_two_concurrent_analyze_calls(self, client_with_engine):
        """Two simultaneous analyze requests should each return valid, independent results."""
        # We run two different positions so we can verify each result is correct.
        pos1 = STARTPOS_FEN
        pos2 = FOOLS_MATE_PRE_FEN

        results = {}

        def call(label, fen):
            # Create a fresh app+client per thread to avoid Flask test-client
            # thread-safety issues.  The engine bridge itself is what we're
            # testing for concurrency safety.
            import os
            import sys
            import pathlib
            import chess.engine as ce

            original_popen = ce.SimpleEngine.popen_uci
            fake = str(pathlib.Path(__file__).parent / "fake_stockfish.py")

            def patched_popen(cmd, **kw):
                if isinstance(cmd, str) and cmd.endswith("fake_stockfish.py"):
                    cmd = [sys.executable, cmd]
                return original_popen(cmd, **kw)

            # Can't use monkeypatch in threads; patch directly then restore.
            ce.SimpleEngine.popen_uci = staticmethod(patched_popen)
            os.environ["STOCKFISH_PATH"] = fake
            try:
                from app import create_app
                app = create_app({"TESTING": True})
                with app.test_client() as c:
                    r = c.post("/api/engine/analyze", json={"fen": fen, "depth": 3})
                    results[label] = r.get_json()
            finally:
                ce.SimpleEngine.popen_uci = staticmethod(original_popen)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(call, "pos1", pos1)
            f2 = executor.submit(call, "pos2", pos2)
            f1.result()
            f2.result()

        assert results["pos1"]["best_move"] == "e2e4", f"pos1 wrong: {results['pos1']}"
        assert results["pos2"]["evaluation"]["type"] == "mate", f"pos2 wrong: {results['pos2']}"
        # Results are independent — pos1 did not bleed into pos2 or vice versa.
        assert results["pos1"]["best_move"] != results["pos2"]["best_move"] or \
               results["pos1"]["evaluation"] != results["pos2"]["evaluation"]


# ---------------------------------------------------------------------------
# Health endpoint (normal operation)
# ---------------------------------------------------------------------------

class TestHealthEndpoint:
    def test_health_200(self, client_with_engine):
        res = health(client_with_engine)
        assert res.status_code == 200

    def test_health_available_true(self, client_with_engine):
        data = health(client_with_engine).get_json()
        assert data["available"] is True

    def test_health_engine_field(self, client_with_engine):
        data = health(client_with_engine).get_json()
        assert data["engine"] == "stockfish"

    def test_health_version_non_empty(self, client_with_engine):
        data = health(client_with_engine).get_json()
        assert isinstance(data["version"], str)
        assert len(data["version"]) > 0
