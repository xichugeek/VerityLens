FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 VERITY_DATA=/data VERITY_BROWSER=/usr/bin/chromium
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg chromium fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 verity \
    && mkdir -p /data && chown verity:verity /data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# The Node executable bundled with the Python Playwright driver links libatomic.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/* && python -m playwright --version
COPY backend/ backend/
COPY scripts/colab_*.py scripts/
COPY --from=web /web/dist/ frontend/dist/
USER verity
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=3)"
CMD ["python","-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8765"]
