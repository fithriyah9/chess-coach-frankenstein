"""Tests for the coach-blunders feature.

Covers all acceptance criteria from .kiro/specs/coach-blunders.md:
  AC-CB-01  Known blunder input returns explanation mentioning played + best move.
  AC-CB-02  Explanation is ≤120 words.
  AC-CB-03  Response includes a non-empty concept_label.
  AC-CB-04  Simulated LLM API failure (mock returning 500) → 502, not 500.
  AC-CB-05  Swapping the LLM provider in config requires no route code changes.
  AC-CB-06  Session summary aggregates counts across a sequence of moves.

Providers used:
  - LocalProvider (default, offline) — via get_provider() with no env vars.
  - FakeProvider / FailingProvider — injected by monkeypatching get_provider.

NOTE: The route module calls get_provider() on each request, so monkeypatching
app.coach.llm.get_provider (or app.routes.coach.get_provider) controls the
active provider without touching route code — that IS the AC-CB-05 test.
"""

import pytest

from app import create_app
from app.coach.llm import (
    CoachProviderError,
    HTTPProvider,
    LLMProvider,
    LocalProvider,
    get_provider,
)
from app.coach.prompt import build_prompt
from app.routes import coach as coach_route


# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

STARTPOS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# Position after 1.f3? e5 — Black to move; a known weak-move setup.
# Black plays f7f6 (weakens the king) instead of d7d5 (challenging the center).
BLUNDER_FEN = "rnbqkbnr/pppppppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR b KQkq - 0 2"

BLUNDER_BODY = {
    "fen": BLUNDER_FEN,
    "played_move": "f7f6",
    "best_move": "d7d5",
    "cp_loss": 180,
    "classification": "blunder",
    "side": "black",
    "session_id": "test-session-1",
}


# ---------------------------------------------------------------------------
# Test provider stubs
# ---------------------------------------------------------------------------

class FakeProvider(LLMProvider):
    """Deterministic test provider that echoes a realistic coach reply."""

    def explain(self, prompt: str) -> str:
        # Extract moves so the reply genuinely mentions them (AC-CB-01).
        import re

        played = re.search(r"Played move:\s*(\S+)", prompt).group(1)
        best = re.search(r"Best move:\s*(\S+)", prompt).group(1)
        return (
            f"Playing {played} weakened your king's shelter and gave the "
            f"opponent a target. {best} instead would have challenged the "
            f"center and kept your position solid. Keep working on your "
            f"opening principles — you're improving. Concept: King safety."
        )


class FailingProvider(LLMProvider):
    """Simulates a hard provider failure (network / API 500)."""

    def explain(self, prompt: str) -> str:
        raise CoachProviderError("simulated HTTP 500 from LLM API")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def app_fixture():
    app = create_app({"TESTING": True})
    yield app
    # Reset the in-memory session store between tests.
    coach_route._SESSION_STORE.clear()


@pytest.fixture()
def client(app_fixture):
    with app_fixture.test_client() as c:
        yield c


@pytest.fixture()
def local_client(app_fixture, monkeypatch):
    """Client with the deterministic LocalProvider forced (default offline)."""
    monkeypatch.setattr(coach_route, "get_provider", lambda: LocalProvider())
    with app_fixture.test_client() as c:
        yield c


@pytest.fixture()
def fake_client(app_fixture, monkeypatch):
    """Client with the FakeProvider injected via provider swap."""
    monkeypatch.setattr(coach_route, "get_provider", lambda: FakeProvider())
    with app_fixture.test_client() as c:
        yield c


@pytest.fixture()
def failing_client(app_fixture, monkeypatch):
    """Client with a provider that raises CoachProviderError."""
    monkeypatch.setattr(coach_route, "get_provider", lambda: FailingProvider())
    with app_fixture.test_client() as c:
        yield c


def post_explain(client, body=None):
    return client.post(
        "/api/coach/explain",
        json=body if body is not None else BLUNDER_BODY,
        content_type="application/json",
    )


# ---------------------------------------------------------------------------
# REQ-CB-02: prompt builder — dedicated function, correct fields
# ---------------------------------------------------------------------------

class TestPromptBuilder:
    def test_build_prompt_contains_all_fields(self):
        prompt = build_prompt(
            fen=BLUNDER_FEN,
            played_move="f7f6",
            best_move="d7d5",
            cp_loss=180,
            classification="blunder",
            side="black",
        )
        assert BLUNDER_FEN in prompt
        assert "f7f6" in prompt
        assert "d7d5" in prompt
        assert "180" in prompt
        assert "blunder" in prompt
        assert "black" in prompt

    def test_build_prompt_instructs_word_limit(self):
        prompt = build_prompt(
            fen=STARTPOS_FEN,
            played_move="e2e4",
            best_move="e2e4",
            cp_loss=0,
            classification="best",
            side="white",
        )
        assert "120 words" in prompt

    def test_build_prompt_instructs_concept_line(self):
        prompt = build_prompt(
            fen=STARTPOS_FEN,
            played_move="e2e4",
            best_move="e2e4",
            cp_loss=0,
            classification="best",
            side="white",
        )
        assert "Concept:" in prompt

    def test_build_prompt_instructs_encouraging_tone(self):
        prompt = build_prompt(
            fen=STARTPOS_FEN,
            played_move="e2e4",
            best_move="e2e4",
            cp_loss=0,
            classification="best",
            side="white",
        )
        assert "encouraging" in prompt.lower()


# ---------------------------------------------------------------------------
# AC-CB-01 / 02 / 03: explanation content and shape
# ---------------------------------------------------------------------------

class TestExplainContent:
    def test_explain_200_with_fake_provider(self, fake_client):
        res = post_explain(fake_client)
        assert res.status_code == 200

    def test_explanation_mentions_played_and_best_move(self, fake_client):
        """AC-CB-01: explanation mentions the played move and best move."""
        data = post_explain(fake_client).get_json()
        assert "f7f6" in data["explanation"]
        assert "d7d5" in data["explanation"]

    def test_explanation_le_120_words(self, fake_client):
        """AC-CB-02: explanation ≤120 words."""
        data = post_explain(fake_client).get_json()
        assert len(data["explanation"].split()) <= 120

    def test_concept_label_non_empty(self, fake_client):
        """AC-CB-03: response has non-empty concept_label."""
        data = post_explain(fake_client).get_json()
        assert data["concept_label"]
        assert isinstance(data["concept_label"], str)
        assert data["concept_label"].strip() != ""

    def test_local_provider_also_mentions_moves(self, local_client):
        """Default offline provider satisfies AC-CB-01/02/03 too."""
        data = post_explain(local_client).get_json()
        assert "f7f6" in data["explanation"]
        assert "d7d5" in data["explanation"]
        assert len(data["explanation"].split()) <= 120
        assert data["concept_label"].strip() != ""

    def test_local_provider_offline_no_network(self, local_client, monkeypatch):
        """LocalProvider must not touch the network — poison httpx.post."""
        import app.coach.llm as llm_mod

        def _poison(*a, **kw):
            raise AssertionError("LocalProvider must not make HTTP calls")

        monkeypatch.setattr(llm_mod.httpx, "post", _poison)
        res = post_explain(local_client)
        assert res.status_code == 200


# ---------------------------------------------------------------------------
# AC-CB-04: provider failure → 502 (not 500)
# ---------------------------------------------------------------------------

class TestProviderFailure:
    def test_failing_provider_returns_502(self, failing_client):
        """AC-CB-04: simulated LLM failure yields 502, not 500."""
        res = post_explain(failing_client)
        assert res.status_code == 502
        assert res.status_code != 500

    def test_502_body_has_coach_unavailable(self, failing_client):
        data = post_explain(failing_client).get_json()
        assert data["error"] == "coach_unavailable"

    def test_502_body_does_not_leak_raw_error(self, failing_client):
        """Raw provider error text must not appear in the response."""
        data = post_explain(failing_client).get_json()
        assert "simulated HTTP 500" not in str(data)
        assert "CoachProviderError" not in str(data)

    def test_http_provider_wraps_api_500(self, monkeypatch):
        """HTTPProvider converts an HTTP 500 into CoachProviderError."""
        import httpx

        class _Resp500:
            status_code = 500

            def raise_for_status(self):
                raise httpx.HTTPStatusError(
                    "Server error", request=None, response=None
                )

        def _fake_post(*a, **kw):
            return _Resp500()

        provider = HTTPProvider(
            api_key="sk-test", api_base="https://example.test/v1", model="m"
        )
        monkeypatch.setattr("app.coach.llm.httpx.post", _fake_post)
        with pytest.raises(CoachProviderError):
            provider.explain("test prompt")


# ---------------------------------------------------------------------------
# AC-CB-05: provider swap via config only (no route code change)
# ---------------------------------------------------------------------------

class TestProviderSwap:
    def test_get_provider_local_by_default(self, monkeypatch):
        monkeypatch.delenv("COACH_PROVIDER", raising=False)
        monkeypatch.delenv("COACH_API_KEY", raising=False)
        assert isinstance(get_provider(), LocalProvider)

    def test_get_provider_local_when_no_api_key(self, monkeypatch):
        monkeypatch.setenv("COACH_PROVIDER", "")
        monkeypatch.delenv("COACH_API_KEY", raising=False)
        assert isinstance(get_provider(), LocalProvider)

    def test_get_provider_http_when_key_set(self, monkeypatch):
        monkeypatch.setenv("COACH_PROVIDER", "openai")
        monkeypatch.setenv("COACH_API_KEY", "sk-test-123")
        monkeypatch.setenv("COACH_API_BASE", "https://api.example.test/v1")
        monkeypatch.setenv("COACH_MODEL", "gpt-test-9")
        provider = get_provider()
        assert isinstance(provider, HTTPProvider)
        assert provider._model == "gpt-test-9"
        assert provider._api_base == "https://api.example.test/v1"

    def test_get_provider_local_explicit(self, monkeypatch):
        monkeypatch.setenv("COACH_PROVIDER", "local")
        monkeypatch.setenv("COACH_API_KEY", "sk-ignored")
        assert isinstance(get_provider(), LocalProvider)

    def test_swap_by_env_changes_route_behavior(self, app_fixture, monkeypatch):
        """Changing env (not route code) switches the effective provider.

        With no API key → LocalProvider.  With key+base → HTTPProvider.
        The route module imports get_provider at call time, so env-only
        config is enough.  We verify the factory output type change.
        """
        monkeypatch.delenv("COACH_API_KEY", raising=False)
        monkeypatch.delenv("COACH_PROVIDER", raising=False)
        assert isinstance(get_provider(), LocalProvider)

        monkeypatch.setenv("COACH_API_KEY", "sk-x")
        monkeypatch.setenv("COACH_API_BASE", "https://api.example.test/v1")
        monkeypatch.setenv("COACH_MODEL", "m2")
        assert isinstance(get_provider(), HTTPProvider)

        # Route handler itself must be the unmodified view function — the swap
        # happened purely through get_provider's env reads.
        import inspect

        src = inspect.getsource(coach_route.coach_explain)
        assert "HTTPProvider" not in src
        assert "LocalProvider" not in src
        assert "get_provider" in src


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

class TestValidation:
    def test_missing_fields_400(self, client):
        res = client.post(
            "/api/coach/explain",
            json={"fen": STARTPOS_FEN},
            content_type="application/json",
        )
        assert res.status_code == 400
        assert "detail" in res.get_json()

    def test_non_json_body_400(self, client):
        res = client.post("/api/coach/explain", data="not json")
        assert res.status_code == 400

    def test_bad_cp_loss_400(self, client):
        body = dict(BLUNDER_BODY)
        body["cp_loss"] = "not-a-number"
        res = post_explain(client, body)
        assert res.status_code == 400


# ---------------------------------------------------------------------------
# AC-CB-06 / REQ-CB-07: session summary aggregation
# ---------------------------------------------------------------------------

# A sequence of moves for the summary test: 2 blunders, 1 mistake, 1 inaccuracy,
# plus a "good" move that should not increment any problem counter.
SEQUENCE = [
    {"played_move": "f7f6", "best_move": "d7d5", "cp_loss": 180, "classification": "blunder"},
    {"played_move": "g7g5", "best_move": "d7d5", "cp_loss": 250, "classification": "blunder"},
    {"played_move": "e7e6", "best_move": "d7d5", "cp_loss": 90, "classification": "mistake"},
    {"played_move": "a7a6", "best_move": "d7d5", "cp_loss": 40, "classification": "inaccuracy"},
    {"played_move": "b8c6", "best_move": "b8c6", "cp_loss": 0, "classification": "good"},
]


class TestSummary:
    def test_unknown_session_all_zero(self, fake_client):
        """Unknown session_id → zero counts and empty lists."""
        res = fake_client.get("/api/coach/summary?session_id=no-such-session")
        assert res.status_code == 200
        data = res.get_json()
        assert data["blunders"] == 0
        assert data["mistakes"] == 0
        assert data["inaccuracies"] == 0
        assert data["top_blunders"] == []
        assert data["recommended_theme"] in ("General improvement", "Chess fundamentals")

    def test_summary_aggregates_counts(self, fake_client):
        """AC-CB-06: counts aggregate across a sequence of explained moves."""
        for move in SEQUENCE:
            body = dict(BLUNDER_BODY)
            body.update(move)
            body["session_id"] = "seq-1"
            res = post_explain(fake_client, body)
            assert res.status_code == 200, f"explain failed for {move}"

        data = fake_client.get("/api/coach/summary?session_id=seq-1").get_json()
        assert data["blunders"] == 2
        assert data["mistakes"] == 1
        assert data["inaccuracies"] == 1
        # good moves do not appear in any problem count
        assert data["blunders"] + data["mistakes"] + data["inaccuracies"] == 4

    def test_top_blunders_sorted_by_cp_loss(self, fake_client):
        for move in SEQUENCE:
            body = dict(BLUNDER_BODY)
            body.update(move)
            body["session_id"] = "seq-2"
            post_explain(fake_client, body)

        data = fake_client.get("/api/coach/summary?session_id=seq-2").get_json()
        tops = data["top_blunders"]
        assert len(tops) == 3
        assert tops[0]["cp_loss"] >= tops[1]["cp_loss"] >= tops[2]["cp_loss"]
        assert tops[0]["cp_loss"] == 250
        assert tops[0]["move"] == "g7g5"
        for entry in tops:
            assert {"move", "cp_loss", "explanation"} <= set(entry)

    def test_recommended_theme_present(self, fake_client):
        for move in SEQUENCE:
            body = dict(BLUNDER_BODY)
            body.update(move)
            body["session_id"] = "seq-3"
            post_explain(fake_client, body)

        data = fake_client.get("/api/coach/summary?session_id=seq-3").get_json()
        assert data["recommended_theme"]
        assert isinstance(data["recommended_theme"], str)

    def test_sessions_are_isolated(self, fake_client):
        body = dict(BLUNDER_BODY)
        body["session_id"] = "iso-a"
        post_explain(fake_client, body)

        other = fake_client.get("/api/coach/summary?session_id=iso-b").get_json()
        assert other["blunders"] == 0
        mine = fake_client.get("/api/coach/summary?session_id=iso-a").get_json()
        assert mine["blunders"] == 1

    def test_explain_without_session_id_ok(self, fake_client):
        body = dict(BLUNDER_BODY)
        body.pop("session_id")
        res = post_explain(fake_client, body)
        assert res.status_code == 200


# ---------------------------------------------------------------------------
# LocalProvider internals
# ---------------------------------------------------------------------------

class TestLocalProvider:
    def test_king_safety_concept_for_weakening_move(self):
        provider = LocalProvider()
        prompt = build_prompt(
            fen=BLUNDER_FEN,
            played_move="f7f6",
            best_move="d7d5",
            cp_loss=180,
            classification="blunder",
            side="black",
        )
        explanation = provider.explain(prompt)
        assert len(explanation.split()) <= 120
        assert "f7f6" in explanation
        assert "d7d5" in explanation
        assert "Concept:" in explanation

    def test_deterministic_output(self):
        provider = LocalProvider()
        prompt = build_prompt(
            fen=BLUNDER_FEN,
            played_move="f7f6",
            best_move="d7d5",
            cp_loss=180,
            classification="blunder",
            side="black",
        )
        assert provider.explain(prompt) == provider.explain(prompt)
