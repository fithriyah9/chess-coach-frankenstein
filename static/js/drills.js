/**
 * drills.js — Chess Coach Frankenstein
 *
 * Drills panel flow:
 *   1. Player picks a concept from the dropdown and clicks "Start drill".
 *   2. POST /api/drills/generate  → drill card with FEN loaded onto the board.
 *   3. Player enters a move in UCI and clicks "Submit".
 *   4. POST /api/drills/submit    → show feedback + running score.
 *   5. "Next drill" button fetches another unseen drill in the same session.
 */

"use strict";

// ── DOM refs ──────────────────────────────────────────────────────────────────
const conceptSelect   = document.getElementById("drill-concept");
const diffSelect      = document.getElementById("drill-difficulty");
const startDrillBtn   = document.getElementById("start-drill-btn");
const drillCard       = document.getElementById("drill-card");
const drillInstruct   = document.getElementById("drill-instruction");
const drillConceptLbl = document.getElementById("drill-concept-label");
const drillDiffLbl    = document.getElementById("drill-diff-label");
const drillMoveInput  = document.getElementById("drill-move-input");
const submitMoveBtn   = document.getElementById("submit-move-btn");
const nextDrillBtn    = document.getElementById("next-drill-btn");
const drillFeedback   = document.getElementById("drill-feedback");
const drillFeedbackTxt= document.getElementById("drill-feedback-text");
const drillScoreEl    = document.getElementById("drill-score");
const drillStatus     = document.getElementById("drill-status");

// ── State ─────────────────────────────────────────────────────────────────────
let drillSessionId = null;
let currentDrillId = null;
let currentConcept = null;
let moveSubmitted   = false;  // prevent double-submit per drill

// ── Helpers ───────────────────────────────────────────────────────────────────

function setDrillStatus(text, severity = "info") {
  drillStatus.textContent = text;
  drillStatus.className = `board-status board-status--${severity}`;
}

function clearDrillStatus() {
  drillStatus.textContent = "";
  drillStatus.className = "board-status";
}

/** Load a FEN onto the main board by calling the same /api/board/load endpoint
 *  that board.js uses, then re-renders the board grid. */
async function loadDrillFen(fen) {
  const res = await fetch("/api/board/load", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fen }),
  });
  const data = await res.json();
  if (res.ok && typeof renderBoard === "function") {
    // Update the FEN input so the board stays in sync
    const fenInput = document.getElementById("fen-input");
    if (fenInput) fenInput.value = fen;
    renderBoard(data.pieces);
    // Clear the board status line
    const boardStatus = document.getElementById("board-status");
    if (boardStatus) {
      boardStatus.textContent = "";
      boardStatus.className = "board-status";
    }
  }
}

/** Show the drill card with the retrieved drill data. */
function showDrillCard(drill) {
  currentDrillId = drill.drill_id;
  drillInstruct.textContent   = drill.instruction;
  drillConceptLbl.textContent = drill.concept;
  drillDiffLbl.textContent    = drill.difficulty;
  drillCard.hidden            = false;
  drillFeedback.hidden        = true;
  drillMoveInput.value        = "";
  drillMoveInput.disabled     = false;
  submitMoveBtn.disabled      = false;
  nextDrillBtn.hidden         = true;
  moveSubmitted               = false;
}

function showScore(score) {
  drillScoreEl.textContent = `Score: ${score.correct} / ${score.total}`;
}

// ── Start drill ───────────────────────────────────────────────────────────────

async function startDrill() {
  const concept    = conceptSelect.value;
  const difficulty = diffSelect.value || null;

  if (!concept) {
    setDrillStatus("Choose a concept first.", "warn");
    return;
  }

  currentConcept = concept;
  startDrillBtn.disabled = true;
  clearDrillStatus();

  try {
    const body = { concept_label: concept };
    if (difficulty) body.difficulty = difficulty;
    if (drillSessionId) body.session_id = drillSessionId;

    const res = await fetch("/api/drills/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();

    if (!res.ok) {
      setDrillStatus(data.detail ?? "Could not load a drill.", "error");
      return;
    }

    drillSessionId = data.session_id;
    showDrillCard(data);
    await loadDrillFen(data.fen);
    setDrillStatus(`Drill loaded (${concept}).`, "info");
  } catch (err) {
    setDrillStatus(`Network error: ${err.message}`, "error");
  } finally {
    startDrillBtn.disabled = false;
  }
}

// ── Submit move ───────────────────────────────────────────────────────────────

async function submitMove() {
  if (!currentDrillId) {
    setDrillStatus("Start a drill first.", "warn");
    return;
  }
  if (moveSubmitted) return; // guard against double submit

  const move = drillMoveInput.value.trim().toLowerCase();
  if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move)) {
    setDrillStatus("Enter a move in UCI format, e.g. e1g1 or b7b8q.", "warn");
    return;
  }

  submitMoveBtn.disabled = true;
  drillMoveInput.disabled = true;
  clearDrillStatus();

  try {
    const res = await fetch("/api/drills/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        drill_id: currentDrillId,
        played_move: move,
        session_id: drillSessionId,
      }),
    });
    const data = await res.json();

    if (!res.ok) {
      setDrillStatus(data.detail ?? "Submit failed.", "error");
      submitMoveBtn.disabled = false;
      drillMoveInput.disabled = false;
      return;
    }

    moveSubmitted = true;

    // Render feedback
    if (data.correct) {
      drillFeedbackTxt.textContent = `✓ ${data.message}`;
      drillFeedback.className = "drill-feedback drill-feedback--correct";
    } else {
      drillFeedbackTxt.textContent =
        `✗ Incorrect. Best move: ${data.correct_move}. ${data.explanation}`;
      drillFeedback.className = "drill-feedback drill-feedback--incorrect";
    }
    drillFeedback.hidden = false;

    if (data.session_score) showScore(data.session_score);

    // Show "Next drill" button
    nextDrillBtn.hidden = false;
  } catch (err) {
    setDrillStatus(`Network error: ${err.message}`, "error");
    submitMoveBtn.disabled = false;
    drillMoveInput.disabled = false;
  }
}

// ── Next drill ────────────────────────────────────────────────────────────────

async function nextDrill() {
  if (!currentConcept) return;

  nextDrillBtn.disabled = true;
  clearDrillStatus();

  try {
    const params = new URLSearchParams({ concept_label: currentConcept });
    if (drillSessionId) params.set("session_id", drillSessionId);
    const diff = diffSelect.value;
    if (diff) params.set("difficulty", diff);

    const res = await fetch(`/api/drills/next?${params.toString()}`);
    const data = await res.json();

    if (!res.ok) {
      if (res.status === 404) {
        setDrillStatus("🎉 You have completed all drills for this concept! Start a new session.", "warn");
        nextDrillBtn.hidden = true;
      } else {
        setDrillStatus(data.detail ?? "Could not load next drill.", "error");
      }
      return;
    }

    drillSessionId = data.session_id;
    showDrillCard(data);
    await loadDrillFen(data.fen);
    setDrillStatus(`Next drill loaded (${currentConcept}).`, "info");
  } catch (err) {
    setDrillStatus(`Network error: ${err.message}`, "error");
  } finally {
    nextDrillBtn.disabled = false;
  }
}

// ── Event listeners ───────────────────────────────────────────────────────────
startDrillBtn.addEventListener("click", startDrill);
submitMoveBtn.addEventListener("click", submitMove);
nextDrillBtn.addEventListener("click", nextDrill);

drillMoveInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") submitMove();
});
