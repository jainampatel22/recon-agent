"""Vercel entrypoint for the API project (recon-agent-api). The app lives in api/recon."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "api"))

from recon.main import app  # noqa: E402,F401
