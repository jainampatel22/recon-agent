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
CMD ["uvicorn", "recon.main:app", "--host", "0.0.0.0", "--port", "8201"]
