# API + agent. Build from the repo root: docker build -t recon-agent-api .
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api ./api
COPY evals ./evals
COPY config ./config
RUN useradd --create-home recon && mkdir -p /data && chown recon /data
USER recon
WORKDIR /app/api
ENV RECON_DB=/data/recon.db
EXPOSE 8201
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8201/api/ready', timeout=4)"
# One worker: runs take an in-process lock and SQLite has one writer. Logs are JSON on stdout.
CMD ["uvicorn", "recon.main:app", "--host", "0.0.0.0", "--port", "8201", "--no-access-log", "--proxy-headers"]
