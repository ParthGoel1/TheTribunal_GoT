FROM node:26-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
WORKDIR /srv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --locked --no-dev --no-cache
COPY backend/app ./app
COPY --from=frontend /build/dist ./static
# Render lets only group 1000 read secret files, which hold the private case.
RUN useradd --system --no-create-home tribunal && groupadd --force --gid 1000 secrets && usermod --append --groups 1000 tribunal
USER tribunal
ENV PATH="/srv/.venv/bin:$PATH" TRIBUNAL_STATIC_DIR=/srv/static PORT=8000
EXPOSE 8000
# After a stop signal, open requests get 5 seconds and running trials 20 (main.py). Render waits 30.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --timeout-graceful-shutdown 5"]
