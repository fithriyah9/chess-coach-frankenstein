"""Tests for the drills feature — POST /api/drills/generate, GET /api/drills/next,
POST /api/drills/submit — covering all acceptance criteria from
.kiro/specs/drills.md, plus library-integrity checks with python-chess.

Spec coverage:
  AC-DR-01  generate returns a valid drill for each of the 5 core concepts
            (and every FEN in the library is legal, every correct_move is legal)
  AC-DR-02  submit with the correct move -> correct: true
  AC-DR-03  submit with a wrong move -> correct: false + correct_move + explanation
  AC-DR-04  next never repeats a drill within a session
  AC-DR-05  session score updates correctly across a sequence of submits
  AC-DR-06  unknown concept -> HTTP 404
  (extra)   exhausted concept -> HTTP 404
"""

import json
from pathlib import Path

import chess
import pytest

from app import create_app
from app.routes.drills import DRILL_LIBRARY, VALID_CONCEPTS


@pytest.fixture()
def client():
    app = create_app({"TESTING": True})
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_sessions():
    """Start each test with a clean in-memory session store."""
    from app.routes import drills as drills_module
    drills_module._sessions.clear()
    yield
    drills_module._sessions.clear()


# ---------------------------------------------------------------------------
# Library integrity (python-chess)
# ---------------------------------------------------------------------------

class TestDrillLibraryIntegrity:
    def test_every_fen_is_legal_position(self):
        assert len(DRILL_LIBRARY) >= 25  # 5 per concept (REQ-DR-05)
        for drill in DRILL_LIBRARY:
            board = chess.Board(drill["fen"])
            assert board.is_valid(), f"illegal FEN in {drill['id']}: {drill['fen']}"

    def test_every_correct_move_is_legal(self):
        for drill in DRILL_LIBRARY:
            board = chess.Board(drill["fen"])
            legal_uci = {m.uci() for m in board.legal_moves}
            for move in drill["correct_moves"]:
                assert move in legal_uci, (
                    f"{drill['id']}: correct move {move!r} not legal in "
                    f"{len(legal_uci)} legal moves"
                )

    def test_each_concept_has_at_least_five_drills(self):
        counts: dict[str, int] = {}
        for drill in DRILL_LIBRARY:
            counts[drill["concept"]] = counts.get(drill["concept"], 0) + 1
        for concept in VALID_CONCEPTS:
            assert counts.get(concept, 0) >= 5, f"{concept}: {counts.get(concept, 0)} drills"

    def test_difficulty_values_are_valid(self):
        for drill in DRILL_LIBRARY:
            assert drill["difficulty"] in {"beginner", "intermediate", "advanced"}

    def test_library_file_on_disk_matches(self):
        path = Path("engine/drill_library.json")
        with open(path, encoding="utf-8") as fh:
            on_disk = json.load(fh)
        assert {d["id"] for d in on_disk} == {d["id"] for d in DRILL_LIBRARY}


# ---------------------------------------------------------------------------
# AC-DR-01 — generate for each of the 5 core concepts
# ---------------------------------------------------------------------------

class TestGenerate:
    @pytest.mark.parametrize("concept", sorted(VALID_CONCEPTS))
    def test_generate_returns_valid_drill_per_concept(self, client, concept):
        resp = client.post(
            "/api/drills/generate",
            json={"concept_label": concept, "difficulty": "advanced"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["concept"] == concept
        assert data["drill_id"] in {d["id"] for d in DRILL_LIBRARY
                                    if d["concept"] == concept}
        assert chess.Board(data["fen"]).is_valid()
        assert data["instruction"]
        assert data["session_id"]
        # Response never leaks the correct moves (spec: public-safe payload)
        assert "correct_moves" not in data

    def test_generate_with_session_id_reuses_session(self, client):
        r1 = client.post("/api/drills/generate",
                         json={"concept_label": "King safety",
                               "difficulty": "advanced"}).get_json()
        sid = r1["session_id"]
        r2 = client.post("/api/drills/generate",
                         json={"concept_label": "King safety",
                               "difficulty": "advanced",
                               "session_id": sid}).get_json()
        assert r2["session_id"] == sid
        assert r1["drill_id"] != r2["drill_id"]

    def test_generate_unknown_concept_404(self, client):
        resp = client.post(
            "/api/drills/generate",
            json={"concept_label": "Zugzwang avoidance"},
        )
        assert resp.status_code == 404
        assert resp.get_json()["error"] == "unknown_concept"


# ---------------------------------------------------------------------------
# AC-DR-02 / AC-DR-03 — submit correct and wrong moves
# ---------------------------------------------------------------------------

def _present(client, concept="King safety", difficulty="advanced"):
    """Present one drill and return (drill, session_id)."""
    r = client.post("/api/drills/generate",
                    json={"concept_label": concept, "difficulty": difficulty})
    assert r.status_code == 200
    return r.get_json()


class TestSubmit:
    def test_submit_correct_move(self, client):
        drill = _present(client)
        correct = next(d for d in DRILL_LIBRARY if d["id"] == drill["drill_id"])
        resp = client.post("/api/drills/submit", json={
            "drill_id": drill["drill_id"],
            "played_move": correct["correct_moves"][0],
            "session_id": drill["session_id"],
        })
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["correct"] is True
        assert "message" in data and data["message"]

    def test_submit_wrong_move_includes_correct_and_explanation(self, client):
        drill = _present(client)
        board = chess.Board(drill["fen"])
        # Pick a legal move that is NOT in the correct list
        legal = [m.uci() for m in board.legal_moves
                 if m.uci() not in _correct_moves_for(drill["drill_id"])]
        wrong = legal[0]
        resp = client.post("/api/drills/submit", json={
            "drill_id": drill["drill_id"],
            "played_move": wrong,
            "session_id": drill["session_id"],
        })
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["correct"] is False
        expected = _correct_moves_for(drill["drill_id"])[0]
        assert data["correct_move"] == expected
        assert data["explanation"], "explanation must be non-empty"

    def test_submit_accepts_alternative_correct_move(self, client):
        # ps-005 has two accepted correct moves
        drill = next(d for d in DRILL_LIBRARY if d["id"] == "ps-005")
        for move in drill["correct_moves"]:
            resp = client.post("/api/drills/submit", json={
                "drill_id": "ps-005",
                "played_move": move,
                "session_id": "alt-session",
            })
            assert resp.status_code == 200
            assert resp.get_json()["correct"] is True, f"move {move} should be accepted"

    def test_submit_unknown_drill_404(self, client):
        resp = client.post("/api/drills/submit", json={
            "drill_id": "no-such-drill",
            "played_move": "e2e4",
        })
        assert resp.status_code == 404
        assert resp.get_json()["error"] == "unknown_drill"


def _correct_moves_for(drill_id: str) -> list[str]:
    return next(d for d in DRILL_LIBRARY if d["id"] == drill_id)["correct_moves"]


# ---------------------------------------------------------------------------
# AC-DR-04 — /next never repeats a drill within a session
# ---------------------------------------------------------------------------

class TestNextNoRepeats:
    def test_generate_then_next_no_repeat(self, client):
        """The exact reported scenario: generate, then next in the same session."""
        first = client.post(
            "/api/drills/generate",
            json={"concept_label": "King safety", "difficulty": "advanced"},
        ).get_json()
        sid = first["session_id"]
        seen = [first["drill_id"]]

        while True:
            resp = client.get("/api/drills/next", query_string={
                "session_id": sid,
                "concept_label": "King safety",
                "difficulty": "advanced",
            })
            if resp.status_code == 404:
                break
            assert resp.status_code == 200
            data = resp.get_json()
            assert data["drill_id"] not in seen, "repeat within session"
            seen.append(data["drill_id"])

        assert len(seen) == 5  # all five King-safety drills, each exactly once

    @pytest.mark.parametrize("concept", sorted(VALID_CONCEPTS))
    def test_full_concept_cycle_no_repeats(self, client, concept):
        first = client.post(
            "/api/drills/generate",
            json={"concept_label": concept, "difficulty": "advanced"},
        ).get_json()
        sid = first["session_id"]
        seen = [first["drill_id"]]

        while True:
            resp = client.get("/api/drills/next", query_string={
                "session_id": sid, "concept_label": concept, "difficulty": "advanced",
            })
            if resp.status_code == 404:
                break
            seen.append(resp.get_json()["drill_id"])

        n_lib = sum(1 for d in DRILL_LIBRARY if d["concept"] == concept)
        assert len(seen) == n_lib
        assert len(set(seen)) == len(seen)

    def test_exhausted_concept_returns_404(self, client):
        first = client.post(
            "/api/drills/generate",
            json={"concept_label": "Back-rank weakness", "difficulty": "advanced"},
        ).get_json()
        sid = first["session_id"]
        for _ in range(10):
            resp = client.get("/api/drills/next", query_string={
                "session_id": sid,
                "concept_label": "Back-rank weakness",
                "difficulty": "advanced",
            })
            if resp.status_code == 404:
                data = resp.get_json()
                assert data["error"] == "concept_exhausted"
                return
        pytest.fail("concept never exhausted (more than 10 drills?)")

    def test_next_unknown_concept_404(self, client):
        resp = client.get("/api/drills/next", query_string={
            "concept_label": "Fianchetto mastery",
        })
        assert resp.status_code == 404
        assert resp.get_json()["error"] == "unknown_concept"


# ---------------------------------------------------------------------------
# AC-DR-05 — session score across a sequence
# ---------------------------------------------------------------------------

class TestSessionScore:
    def test_score_updates_across_sequence(self, client):
        """Generate 3 drills in one session, then submit correct/wrong/correct.

        generate increments total when it presents each drill, so the 'total'
        counter starts at 3 before any submits.  The 'correct' counter only
        grows on submit (first attempt, right answer).
        """
        concept = "Passed pawn"
        sid = None
        drills = []
        for _ in range(3):
            body = {"concept_label": concept, "difficulty": "advanced"}
            if sid:
                body["session_id"] = sid
            r = client.post("/api/drills/generate", json=body)
            assert r.status_code == 200
            d = r.get_json()
            sid = d["session_id"]
            drills.append(d)

        assert len({d["drill_id"] for d in drills}) == 3

        # After 3 generates, total=3 and correct=0 (no submits yet)
        # 1st submit: correct → correct should become 1, total stays 3
        r = client.post("/api/drills/submit", json={
            "drill_id": drills[0]["drill_id"],
            "played_move": _correct_moves_for(drills[0]["drill_id"])[0],
            "session_id": sid,
        }).get_json()
        assert r["correct"] is True
        assert r["session_score"] == {"correct": 1, "total": 3}

        # 2nd submit: wrong → correct stays 1, total stays 3
        board = chess.Board(drills[1]["fen"])
        wrong = next(m.uci() for m in board.legal_moves
                     if m.uci() not in _correct_moves_for(drills[1]["drill_id"]))
        r = client.post("/api/drills/submit", json={
            "drill_id": drills[1]["drill_id"],
            "played_move": wrong,
            "session_id": sid,
        }).get_json()
        assert r["correct"] is False
        assert r["session_score"] == {"correct": 1, "total": 3}

        # 3rd submit: correct → correct becomes 2, total stays 3
        r = client.post("/api/drills/submit", json={
            "drill_id": drills[2]["drill_id"],
            "played_move": _correct_moves_for(drills[2]["drill_id"])[0],
            "session_id": sid,
        }).get_json()
        assert r["correct"] is True
        assert r["session_score"] == {"correct": 2, "total": 3}

    def test_resubmit_does_not_double_count(self, client):
        drill = _present(client)
        move = _correct_moves_for(drill["drill_id"])[0]
        payload = {"drill_id": drill["drill_id"], "played_move": move,
                   "session_id": drill["session_id"]}
        r1 = client.post("/api/drills/submit", json=payload).get_json()
        r2 = client.post("/api/drills/submit", json=payload).get_json()
        assert r1["session_score"] == {"correct": 1, "total": 1}
        assert r2["session_score"] == {"correct": 1, "total": 1}, \
            "second attempt on same drill must not change the score"

    def test_sessions_are_isolated(self, client):
        d1 = _present(client, concept="Tactical fork")
        d2 = _present(client, concept="Tactical fork")
        assert d1["session_id"] != d2["session_id"]
        # Both sessions independently present the same first drill
        assert d1["drill_id"] == d2["drill_id"]

        move = _correct_moves_for(d1["drill_id"])[0]
        r1 = client.post("/api/drills/submit", json={
            "drill_id": d1["drill_id"], "played_move": move,
            "session_id": d1["session_id"]}).get_json()
        r2 = client.post("/api/drills/submit", json={
            "drill_id": d2["drill_id"], "played_move": move,
            "session_id": d2["session_id"]}).get_json()
        assert r1["session_score"] == {"correct": 1, "total": 1}
        assert r2["session_score"] == {"correct": 1, "total": 1}
