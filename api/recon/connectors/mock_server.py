"""Run the mock partner portals as their own service (used by docker-compose).

uvicorn recon.connectors.mock_server:app --port 8000
"""
import os
from pathlib import Path

from recon.connectors.mock_services import create_mock_app

ROOT = Path(__file__).resolve().parents[3]
app = create_mock_app(ROOT / "evals" / "datasets" / os.environ.get("RECON_DATASET", "demo-week"))
