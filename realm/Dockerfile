# JobQuest Realm server. Build from the repository root:
#   docker build -f realm/Dockerfile -t jobquest-realm .
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    REALM_HOST=0.0.0.0 REALM_PORT=8800 REALM_DATA_DIR=/data
WORKDIR /app
COPY realm/requirements.txt realm/requirements.txt
RUN pip install --no-cache-dir -r realm/requirements.txt
COPY realm realm
RUN useradd --create-home --uid 10001 realm && mkdir -p /data && chown realm /data
USER realm
VOLUME ["/data"]
EXPOSE 8800
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8800/realm/v1/health')"
CMD ["python", "-m", "realm"]
