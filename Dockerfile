# JobQuest as a shared website on a Linux server (an Oracle Cloud free machine, a spare PC running Linux).
# Most people should host on Windows instead: install JobQuest and turn on Settings -> Share. See HOSTING.md.
#   docker compose up -d        (from the repository root; see docker-compose.yml)
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    JOBQUEST_HOST_MODE=1 JOBQUEST_DATA_DIR=/data JOBQUEST_BIND=0.0.0.0 JOBQUEST_PORT=8765 \
    FORWARDED_ALLOW_IPS=*
WORKDIR /app
COPY requirements.txt .
# No tray icon, no Auto-apply browser, and no built-in voice on a server: ptts is a compiled extension that may
# have no wheel for the server's processor (Oracle's free machines are ARM), and browsers speak for themselves.
RUN grep -v -i -E "^(pystray|playwright|ptts)" requirements.txt > server-requirements.txt \
    && pip install --no-cache-dir -r server-requirements.txt
COPY jobquest jobquest
COPY realm realm
COPY --from=web /src/jobquest/static jobquest/static
RUN useradd --create-home --uid 10001 jobquest && mkdir -p /data && chown jobquest /data
USER jobquest
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
CMD ["python", "-m", "jobquest", "--no-tray", "--no-browser"]
