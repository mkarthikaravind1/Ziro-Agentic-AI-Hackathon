# ProofApply agent + web app in one image. The mock job boards run as a separate image (mock-board/Dockerfile).
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/runner ./runner
COPY --from=web /web/dist ./web
ENV FRONTEND_DIST=/srv/web \
    RUNNER_DB=/tmp/proofapply.db \
    BOARD_BASE_URL=http://127.0.0.1:8001 \
    DEMO_ONLY=1 \
    PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["sh", "-c", "uvicorn runner.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
