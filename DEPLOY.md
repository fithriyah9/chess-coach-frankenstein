# Deployment — Chess Coach Frankenstein

The app needs a Stockfish binary at runtime, so the supported deploy route
is the bundled **Dockerfile** (Debian `stockfish` package →
`/usr/games/stockfish`, wired via `STOCKFISH_PATH`).

## Recommended host: Render (free web service, Docker)

1. Push this repo (including `Dockerfile`, `.dockerignore`, `render.yaml`)
   to GitHub.
2. Create a free account at https://render.com (sign in with GitHub).
3. Dashboard → **New → Blueprint**, select the
   `fithriyah9/chess-coach-frankenstein` repo. Render reads `render.yaml`
   and creates the free web service `chess-coach-frankenstein`.
   (Equivalent manual route: New → Web Service → Docker → point at the
   repo's Dockerfile.)
4. Wait for the first build/deploy to finish. Public URL:
   `https://chess-coach-frankenstein.onrender.com`
5. Verify: `/` loads, `/api/engine/health` returns
   `{"available": true, "version": "Stockfish 16"}` (version may vary).

Free-tier caveat: the service sleeps after ~15 minutes idle; the first
request afterwards cold-starts in ~30–60 s. Open the URL once shortly
before sharing it with judges.

## Environment variables

| Variable         | Needed | Notes                                             |
|------------------|--------|---------------------------------------------------|
| `PORT`           | set by host | Gunicorn binds `0.0.0.0:$PORT` (default 10000). |
| `STOCKFISH_PATH` | yes    | Baked into the image: `/usr/games/stockfish`.    |
| `ENGINE_DEPTH`   | no     | Default search depth (12 in the image).           |
| `COACH_PROVIDER` | no     | `local` = deterministic offline coach (default when no API key). |
| `COACH_API_KEY`  | no     | Only if an OpenAI-compatible coach is wanted.     |
| `SECRET_KEY`     | no     | Render generates one via `render.yaml`.           |

If Stockfish is missing the app still runs: the home page and coach work,
`/api/engine/health` reports `available: false`, and engine endpoints
return a clean `503 {"error": "engine_unavailable"}`.

## Local Docker check

```bash
docker build -t chess-coach-frankenstein .
docker run --rm -p 10000:10000 chess-coach-frankenstein
curl http://localhost:10000/api/engine/health
```
