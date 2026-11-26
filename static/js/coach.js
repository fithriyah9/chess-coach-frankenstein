/**
 * coach.js — Chess Coach Frankenstein
 *
 * Coach panel: "played move" input + "Explain my move" button.
 * Flow:
 *   1. Read the currently loaded FEN (from the FEN input / board state).
 *   2. POST /api/engine/compare  { fen, played_move }
 *   3. POST /api/coach/explain   { fen, played_move, best_move, cp_loss, classification, side, session_id }
 *   4. Display classification, cp_loss, explanation, concept label.
 *
 * A per-browser session id is kept in localStorage so the summary
 * endpoint (used by future work) can aggregate across moves.
 */

"use strict";

// ── DOM refs ──────────────────────────────────────────────────────────────────
const playedMoveInput = document.getElementById("played-move-input");
const explainBtn      = document.getElementById("explain-btn");
const coachStatus     = document.getElementById("coach-status");
const coachResult     = document.getElementById("coach-result");
const classificationEl = document.getElementById("coach-classification");
const cpLossEl        = document.getElementById("coach-cp-loss");
const explanationEl   = document.getElementById("coach-explanation");
const conceptEl       = document.getElementById("coach-concept");

// ── Session id ────────────────────────────────────────────────────────────────
function getSessionId() {
  let id = localStorage.getItem("coach_session_id");
  if (!id) {
    id = "sess-" + Math.random().toString(36).slice(2, 10);
    localStorage.setItem("coach_session_id", id);
  }
  return id;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function setCoachStatus(text, severity = "info") {
  coachStatus.textContent = text;
  coachStatus.className = `board-status board-status--${severity}`;
}

/** Read the currently loaded FEN. Uses the FEN input value, which board.js
 *  keeps in sync with the rendered board (it auto-loads "startpos"). */
function currentFen() {
  const input = document.getElementById("fen-input");
  return input ? input.value.trim() : "";
}

/** Infer side to move from the FEN's 2nd field. */
function sideFromFen(fen) {
  const parts = fen.trim().split(/\s+/);
  if (parts.length >= 2 && parts[1] === "b") return "black";
  return "white";
}

// ── Main flow ─────────────────────────────────────────────────────────────────

async function explainMove() {
  const fen = currentFen();
  const played = playedMoveInput.value.trim().toLowerCase();

  if (!fen) {
    setCoachStatus("Load a position on the board first.", "warn");
    return;
  }
  if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(played)) {
    setCoachStatus("Enter a move in UCI format, e.g. e2e4 or f7f6.", "warn");
    return;
  }

  explainBtn.disabled = true;
  coachResult.hidden = true;
  setCoachStatus("Comparing with the engine…", "info");

  try {
    // 1) Engine comparison.
    const cmpRes = await fetch("/api/engine/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fen, played_move: played }),
    });
    const cmp = await cmpRes.json();

    if (!cmpRes.ok) {
      // 400 invalid move / 503 engine unavailable
      const msg = cmp.detail ?? cmp.error ?? "Engine comparison failed.";
      setCoachStatus(msg, "error");
      return;
    }

    // 2) Coach explanation.
    setCoachStatus("Coach is thinking…", "info");
    const explainRes = await fetch("/api/coach/explain", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        fen,
        played_move: cmp.played_move,
        best_move: cmp.best_move,
        cp_loss: cmp.cp_loss,
        classification: cmp.classification,
        side: sideFromFen(fen),
        session_id: getSessionId(),
      }),
    });
    const data = await explainRes.json();

    if (!explainRes.ok) {
      // 502 coach_unavailable, 400 bad request
      const msg = data.error === "coach_unavailable"
        ? "The coach is unavailable right now. Try again in a moment."
        : (data.detail ?? "Coach request failed.");
      setCoachStatus(msg, "error");
      return;
    }

    // 3) Render the result.
    renderResult(cmp, data);
    setCoachStatus("", "info");
  } catch (err) {
    setCoachStatus(`Network error: ${err.message}`, "error");
  } finally {
    explainBtn.disabled = false;
  }
}

function renderResult(cmp, coach) {
  classificationEl.textContent = (cmp.classification || "?").toUpperCase();
  classificationEl.dataset.severity = cmp.classification;
  cpLossEl.textContent = `cp loss: ${cmp.cp_loss} · best: ${cmp.best_move}`;
  explanationEl.textContent = coach.explanation;
  conceptEl.textContent = `Concept: ${coach.concept_label}`;
  coachResult.hidden = false;
}

// ── Event listeners ───────────────────────────────────────────────────────────
explainBtn.addEventListener("click", explainMove);

playedMoveInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") explainMove();
});
