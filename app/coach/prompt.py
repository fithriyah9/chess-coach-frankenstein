"""Prompt builder for the AI coach blunder explanations.

REQ-CB-02: The LLM prompt MUST be constructed programmatically from structured
data and MUST NOT be hardcoded as a raw string in route handlers.

The prompt instructs the LLM to:
  - Reply in ≤120 words (REQ-CB-03).
  - Use an encouraging, instructive tone (REQ-CB-04).
  - Explain what was wrong with the played move.
  - Explain what the best move achieves.
  - End with a "Concept: <label>" line (REQ-CB-01).
"""


def build_prompt(
    fen: str,
    played_move: str,
    best_move: str,
    cp_loss: int,
    classification: str,
    side: str,
) -> str:
    """Build the LLM prompt from structured move data.

    Args:
        fen:            FEN string of the position *before* the played move.
        played_move:    Move the player actually made (UCI notation, e.g. "f7f6").
        best_move:      Engine's recommended best move (UCI notation, e.g. "d7d5").
        cp_loss:        Centipawn loss (non-negative integer).
        classification: Move quality label: "blunder", "mistake", "inaccuracy",
                        "good", "best", or "excellent".
        side:           Side to move: "white" or "black".

    Returns:
        A prompt string ready to send to any LLMProvider.explain().
    """
    return (
        f"You are an encouraging chess coach giving feedback on a single move.\n"
        f"Reply in 120 words or fewer. Use an encouraging, instructive tone — "
        f"never sarcastic or discouraging.\n\n"
        f"Position data:\n"
        f"  FEN: {fen}\n"
        f"  Side to move: {side}\n"
        f"  Played move: {played_move}\n"
        f"  Best move: {best_move}\n"
        f"  Centipawn loss: {cp_loss}\n"
        f"  Classification: {classification}\n\n"
        f"Your reply must:\n"
        f"1. Explain what was tactically or strategically wrong with {played_move}.\n"
        f"2. Explain what {best_move} achieves instead.\n"
        f"3. End with exactly this line: Concept: <one short label>\n"
        f"   (e.g. 'Concept: King safety' or 'Concept: Hanging piece')\n"
    )
