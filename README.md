# ♟ Chess Coach Frankenstein

A chess training web app stitched together from three unrelated parts, built for
the **Kiroween 2026 hackathon, Frankenstein category**.

1. **A Python chess engine bridge** (Stockfish via UCI) — the analysis brain  
2. **A board scanner** — load any position from a FEN string  
3. **An AI coach layer** — explains your biggest blunders in plain language and
   turns them into targeted drills  

Play a position, see where you went wrong, and get told *why* — in words a human
would actually say — then practice exactly that weakness.

---

## Architecture

```
┌───────────────────────────────────────────────────────────────┐
│                      Browser (static JS)                      │
│   Board UI · Move input · Coach panel · Drill session tracker  │
└──────────────────────────────┬────────────────────────────────┘
                               │ HTTP (JSON)
                               ▼
┌───────────────────────────────────────────────────────────────┐
│                       Flask app (app/)                        │
│                                                               │
│  /api/board    /api/engine    /api/coach     /api/drills      │
│     │              │              │               │           │
│  FEN parse &    Stockfish      LLM prompt      drill lib     │
│  validation     analysis       construction    selection      │
└─────┼──────────────┼──────────────┼───────────────┼───────────┘
      │              │              │               │
      ▼              ▼              ▼               ▼
┌───────────┐  ┌────────────┐  ┌────────────┐  ┌─────────────┐
│ python-   │  │ engine/    │  │ LLM        │  │ drill_      │
│ chess     │  │ stockfish  │  │ provider   │  │ library     │
│ library   │  │ bridge     │  │ (via httpx)│  │ (JSON/SQLite│
│           │  │ (UCI)      │  │            │  │  curated)   │
└───────────┘  └────────────┘  └────────────┘  └─────────────┘

 Data flow:

 FEN ──validate──► board ──before/after eval──► engine
                       │                          │
                       │                    classification
                       │                    (blunder/mistake/good)
                       │                          │
                       │                          ▼
                       │                    ┌──────────┐
                       │                    │   LLM    │
                       │                    └──────────┘
                       │                   explanation +
                       │                   concept label
                       ▼                          ▼
                 frontend UI  ◄──────────  drill generation
```

---

## Repository layout

```
chess-coach-frankenstein/
├── app/
│   ├── __init__.py          # Flask app factory
│   └── routes/
│       ├── board.py         # /api/board   (blueprint stub)
│       ├── engine.py        # /api/engine  (blueprint stub)
│       ├── coach.py         # /api/coach   (blueprint stub)
│       └── drills.py        # /api/drills  (blueprint stub)
├── engine/                  # chess engine bridge (placeholder)
├── static/
│   ├── css/main.css
│   └── js/main.js
├── templates/index.html
├── .kiro/
│   ├── steering.md          # architecture and conventions
│   └── specs/
│       ├── board-fen.md
│       ├── engine-bridge.md
│       ├── coach-blunders.md
│       └── drills.md
├── run.py                   # entry point
├── requirements.txt
└── README.md
```

---

## Setup (under 10 minutes)

### Prerequisites

- Python 3.12+
- Stockfish binary (see below)
- An LLM API key (OpenAI or compatible) — optional until the coach feature is implemented

### 1. Clone and create a virtual environment

```bash
git clone <your-repo-url> chess-coach-frankenstein
cd chess-coach-frankenstein
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Install Stockfish

**macOS (Homebrew):**
```bash
brew install stockfish
```

**Ubuntu/Debian:**
```bash
sudo apt install stockfish
```

**Windows:** Download from [stockfishchess.org/download](https://stockfishchess.org/download/)
and note the path to `stockfish.exe`.

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:
- Set `STOCKFISH_PATH` to your Stockfish binary path (find it with `which stockfish`)
- Set `OPENAI_API_KEY` (used later by the coach layer)

### 5. Run

```bash
python run.py
```

Visit [http://localhost:5000](http://localhost:5000). You should see the app
shell with three placeholder panels (Board, AI Coach, Drills).

### 6. Verify (optional)

```bash
python -m flask routes        # list all registered routes
```

---

## Development status

All four core features are implemented, with the full test suite passing
(`timeout 120 .venv/bin/pytest`). Implementation order:

| Feature | Spec | Status |
|---------|------|--------|
| Board FEN loader | `.kiro/specs/board-fen.md` | ✅ Implemented |
| Engine bridge | `.kiro/specs/engine-bridge.md` | ✅ Implemented |
| Coach blunders | `.kiro/specs/coach-blunders.md` | ✅ Implemented |
| Drills | `.kiro/specs/drills.md` | ✅ Implemented |

---

## Why Flask (not FastAPI)?

Flask was chosen over FastAPI for this project because:
- The API surface is small (4 endpoint groups) and fully synchronous — Stockfish
  evaluation via subprocess is blocking, not async.
- Flask's blueprint structure cleanly maps one blueprint per feature domain.
- No async/Pydantic overhead is justified until (and unless) concurrent engine
  sessions or LLM streaming become a requirement.

---

## License

MIT (hackathon build).
