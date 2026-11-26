/**
 * board.js — Chess Coach Frankenstein
 *
 * Handles the FEN input → POST /api/board/load → render 8×8 board pipeline.
 * No external libraries; uses Unicode chess glyphs for pieces.
 */

"use strict";

// ── Unicode glyphs ────────────────────────────────────────────────────────────
const GLYPHS = {
  white: { king: "♔", queen: "♕", rook: "♖", bishop: "♗", knight: "♘", pawn: "♙" },
  black: { king: "♚", queen: "♛", rook: "♜", bishop: "♝", knight: "♞", pawn: "♟" },
};

// ── DOM refs ──────────────────────────────────────────────────────────────────
const fenInput  = document.getElementById("fen-input");
const loadBtn   = document.getElementById("load-btn");
const statusEl  = document.getElementById("board-status");
const boardGrid = document.getElementById("board-grid");

// ── Helpers ───────────────────────────────────────────────────────────────────

/**
 * Convert a square name like "e4" to { file: 4, rank: 3 } (0-indexed).
 * file 0=a … 7=h, rank 0=1 … 7=8.
 */
function squareToCoords(name) {
  return {
    file: name.charCodeAt(0) - "a".charCodeAt(0), // 0–7
    rank: parseInt(name[1], 10) - 1,              // 0–7
  };
}

/**
 * Build an empty 8×8 piece map (rank 7 … 0, file 0 … 7) → null.
 * Layout: grid[rank][file]; rank 7 is the top row (rank 8 on the board).
 */
function emptyPieceMap() {
  return Array.from({ length: 8 }, () => Array(8).fill(null));
}

/**
 * Populate the board grid DOM with 64 squares, top-left = a8.
 */
function renderBoard(pieces) {
  // Build lookup: "e4" → { color, type }
  const pieceMap = emptyPieceMap();
  for (const p of pieces) {
    const { file, rank } = squareToCoords(p.square);
    pieceMap[rank][file] = p;
  }

  boardGrid.innerHTML = "";

  // Render rank 8 (index 7) down to rank 1 (index 0).
  for (let rankIdx = 7; rankIdx >= 0; rankIdx--) {
    for (let fileIdx = 0; fileIdx < 8; fileIdx++) {
      const cell = document.createElement("div");
      const isLight = (rankIdx + fileIdx) % 2 === 1;
      cell.className = `square ${isLight ? "light" : "dark"}`;

      const piece = pieceMap[rankIdx][fileIdx];
      if (piece) {
        const glyph = document.createElement("span");
        glyph.className = `piece piece-${piece.color}`;
        glyph.textContent = GLYPHS[piece.color][piece.type] ?? "?";
        glyph.setAttribute(
          "aria-label",
          `${piece.color} ${piece.type} on ${String.fromCharCode(97 + fileIdx)}${rankIdx + 1}`
        );
        cell.appendChild(glyph);
      }

      boardGrid.appendChild(cell);
    }
  }
}

/**
 * Set the status message. severity: "info" | "error" | "warn"
 */
function setStatus(text, severity = "info") {
  statusEl.textContent = text;
  statusEl.className = `board-status board-status--${severity}`;
}

function clearStatus() {
  statusEl.textContent = "";
  statusEl.className = "board-status";
}

// ── Load handler ──────────────────────────────────────────────────────────────
async function loadFen() {
  const fen = fenInput.value.trim();
  if (!fen) {
    setStatus("Enter a FEN string or 'startpos'.", "warn");
    return;
  }

  loadBtn.disabled = true;
  clearStatus();

  try {
    const res = await fetch("/api/board/load", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fen }),
    });

    const data = await res.json();

    if (!res.ok) {
      // 400: { error, detail }
      setStatus(data.detail ?? "Invalid FEN.", "error");
      return;
    }

    // Render the board.
    renderBoard(data.pieces);

    // Build a status line for check / checkmate / stalemate.
    if (data.is_checkmate) {
      setStatus("Checkmate! ☠", "warn");
    } else if (data.is_stalemate) {
      setStatus("Stalemate — draw.", "warn");
    } else if (data.is_check) {
      setStatus("Check! ⚡", "warn");
    } else {
      setStatus(
        `Loaded. ${data.pieces.length} pieces · ${data.legal_moves.length} legal moves.`,
        "info"
      );
    }
  } catch (err) {
    setStatus(`Network error: ${err.message}`, "error");
  } finally {
    loadBtn.disabled = false;
  }
}

// ── Event listeners ───────────────────────────────────────────────────────────
loadBtn.addEventListener("click", loadFen);

fenInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") loadFen();
});

// Auto-load the starting position on page load so the board is never empty.
fenInput.value = "startpos";
loadFen();
