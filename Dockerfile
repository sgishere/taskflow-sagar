# ── Build stage ───────────────────────────────────────────────────────────────
FROM python:3.12-slim AS build

WORKDIR /app

# Install dependencies into a separate directory for clean copying
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Runtime stage ─────────────────────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app

# Copy installed packages
COPY --from=build /install /usr/local

# Copy application code and migrations
COPY backend/ ./backend/
COPY migrations/ ./migrations/

ENV PYTHONPATH=/app/backend

EXPOSE 8080

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
