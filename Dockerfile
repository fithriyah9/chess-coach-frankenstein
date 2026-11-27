# Chess Coach Frankenstein — production image
# Includes the Stockfish binary so the engine endpoints work in the cloud.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STOCKFISH_PATH=/usr/games/stockfish \
    ENGINE_DEPTH=12 \
    COACH_PROVIDER=local

# Debian's stockfish package installs the UCI binary at /usr/games/stockfish.
RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/* \
    && stockfish --help >/dev/null 2>&1 || true

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0

COPY . .

RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 10000

# PaaS hosts inject $PORT; default to 10000 (Render's default) locally.
CMD ["sh", "-c", "gunicorn run:app --bind 0.0.0.0:${PORT:-10000} --workers 2 --timeout 120"]
