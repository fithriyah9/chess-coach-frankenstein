"""LLM provider abstraction for the coach-blunders feature.

REQ-CB-05: The LLM client is behind an abstraction so the provider can be
swapped via config (env vars) without changing route code.

Environment variables:
    COACH_PROVIDER   "local" (default) | "openai" | "openai_compatible"
    COACH_API_KEY    API key (required for HTTP providers)
    COACH_API_BASE   Base URL, default https://api.openai.com/v1
    COACH_MODEL      Model name, default gpt-4o-mini

Provider selection:
    - If COACH_API_KEY is not set → LocalProvider (deterministic, no network)
    - If COACH_PROVIDER == "local" → LocalProvider regardless of key
    - Otherwise → HTTPProvider (OpenAI-compatible chat completions)
"""

import os
import re
from abc import ABC, abstractmethod

import httpx


# ---------------------------------------------------------------------------
# Dedicated exception (REQ-CB-06)
# ---------------------------------------------------------------------------

class CoachProviderError(Exception):
    """Raised when the LLM provider fails or times out."""


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------

class LLMProvider(ABC):
    """Abstract base: one method, prompt-string in → explanation-string out."""

    @abstractmethod
    def explain(self, prompt: str) -> str:
        """Return a plain-language explanation given *prompt*.

        Raises:
            CoachProviderError: on network failure, API error, or timeout.
        """


# ---------------------------------------------------------------------------
# HTTP provider — OpenAI-compatible chat completions (REQ-CB-05)
# ---------------------------------------------------------------------------

_DEFAULT_API_BASE = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"
_TIMEOUT_SECONDS = 20.0


class HTTPProvider(LLMProvider):
    """POST to an OpenAI-compatible /chat/completions endpoint.

    Configured entirely via constructor args (which are read from env vars by
    ``get_provider``).  Route code never sees the provider implementation.
    """

    def __init__(self, api_key: str, api_base: str, model: str) -> None:
        self._api_key = api_key
        self._api_base = api_base.rstrip("/")
        self._model = model

    def explain(self, prompt: str) -> str:
        url = f"{self._api_base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 200,
            "temperature": 0.7,
        }
        try:
            response = httpx.post(
                url,
                headers=headers,
                json=payload,
                timeout=_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise CoachProviderError("LLM request timed out.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            raise CoachProviderError(
                f"LLM API returned HTTP {status}."
            ) from exc
        except httpx.RequestError as exc:
            raise CoachProviderError(f"LLM request failed: {exc}") from exc

        try:
            data = response.json()
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, ValueError) as exc:
            raise CoachProviderError(f"Unexpected LLM response shape: {exc}") from exc


# ---------------------------------------------------------------------------
# Local (deterministic) provider — offline fallback (REQ-CB-05)
# ---------------------------------------------------------------------------

# Heuristics for concept label derivation based on cp_loss and move patterns.
_KING_SAFETY_MOVES = {"f2f3", "f7f6", "g2g4", "g7g5", "h2h4", "h7h5",
                       "f3", "f6", "g4", "g5"}
_CENTER_MOVES = {"d2d4", "e2e4", "d7d5", "e7e5", "c2c4", "c7c5",
                  "d4", "e4", "d5", "e5"}


def _infer_concept(
    played_move: str,
    best_move: str,
    cp_loss: int,
    classification: str,
) -> str:
    """Heuristically derive a concept label from move data."""
    pm = played_move.lower()
    bm = best_move.lower()

    # King safety: weakening pawn moves near the king
    if pm in _KING_SAFETY_MOVES or pm[:4] in _KING_SAFETY_MOVES:
        return "King safety"

    # Hanging piece: very high cp_loss often means a piece was left en prise
    if cp_loss >= 300:
        return "Hanging piece"

    # Mate missed: extreme cp_loss
    if cp_loss >= 700:
        return "Missed tactic"

    # Center control: best move is a central pawn push
    if bm in _CENTER_MOVES or bm[:4] in _CENTER_MOVES:
        return "Center control"

    # Classification-based fallbacks
    if classification == "blunder":
        return "Tactical awareness"
    if classification == "mistake":
        return "Positional judgment"

    return "Piece activity"


_CLASSIFICATIONS = {
    "blunder": "a serious blunder",
    "mistake": "a mistake",
    "inaccuracy": "an inaccuracy",
    "good": "a reasonable move",
    "best": "the best move",
    "excellent": "an excellent move",
}

_SIDE_NAMES = {"white": "White", "black": "Black"}


class LocalProvider(LLMProvider):
    """Deterministic, template-based provider — works fully offline.

    Composes a ≤120-word encouraging explanation from the structured data
    embedded in the prompt by ``build_prompt``.  It extracts the structured
    fields from the prompt using simple regex so the route code stays identical
    regardless of provider.
    """

    # Regex patterns to extract fields from the standard prompt format.
    _RE_FEN = re.compile(r"FEN:\s*(.+)")
    _RE_PLAYED = re.compile(r"Played move:\s*(\S+)")
    _RE_BEST = re.compile(r"Best move:\s*(\S+)")
    _RE_CP_LOSS = re.compile(r"Centipawn loss:\s*(\d+)")
    _RE_CLASS = re.compile(r"Classification:\s*(\S+)")
    _RE_SIDE = re.compile(r"Side to move:\s*(\S+)")

    def explain(self, prompt: str) -> str:
        # Extract structured fields embedded by build_prompt.
        played = self._extract(self._RE_PLAYED, prompt, "your move")
        best = self._extract(self._RE_BEST, prompt, "the best move")
        cp_loss_str = self._extract(self._RE_CP_LOSS, prompt, "0")
        classification = self._extract(self._RE_CLASS, prompt, "move").lower()
        side = self._extract(self._RE_SIDE, prompt, "white").lower()

        try:
            cp_loss = int(cp_loss_str)
        except ValueError:
            cp_loss = 0

        concept = _infer_concept(played, best, cp_loss, classification)
        class_desc = _CLASSIFICATIONS.get(classification, "a move")
        side_name = _SIDE_NAMES.get(side, side.capitalize())
        cp_pawns = cp_loss / 100.0

        # Build the explanation.
        explanation = (
            f"{side_name} played {played}, which turned out to be {class_desc} "
            f"(a loss of about {cp_pawns:.1f} pawns in evaluation). "
            f"The stronger option was {best}, which keeps the position more solid "
            f"and limits the opponent's counterplay. "
            f"Keep this in mind as you develop your sense of the position — "
            f"you're making great progress! "
            f"Concept: {concept}."
        )

        # Ensure ≤120 words (truncate at word boundary if needed).
        words = explanation.split()
        if len(words) > 120:
            # Truncate and re-append the concept line.
            concept_suffix = f" Concept: {concept}."
            budget = 120 - len(concept_suffix.split())
            explanation = " ".join(words[:budget]) + concept_suffix

        return explanation

    @staticmethod
    def _extract(pattern: re.Pattern, text: str, default: str) -> str:
        m = pattern.search(text)
        return m.group(1).strip() if m else default


# ---------------------------------------------------------------------------
# Provider factory (REQ-CB-05)
# ---------------------------------------------------------------------------

def get_provider() -> LLMProvider:
    """Return the configured LLM provider.

    Selection logic:
        1. COACH_PROVIDER == "local" → LocalProvider
        2. COACH_API_KEY not set → LocalProvider (keeps app working offline)
        3. Otherwise → HTTPProvider(COACH_API_KEY, COACH_API_BASE, COACH_MODEL)

    Route code calls ``get_provider()``; swapping providers is purely a config
    change (env vars), no code change needed.
    """
    provider_name = os.environ.get("COACH_PROVIDER", "").lower()
    api_key = os.environ.get("COACH_API_KEY", "")

    if provider_name == "local" or not api_key:
        return LocalProvider()

    api_base = os.environ.get("COACH_API_BASE", _DEFAULT_API_BASE)
    model = os.environ.get("COACH_MODEL", _DEFAULT_MODEL)
    return HTTPProvider(api_key=api_key, api_base=api_base, model=model)
