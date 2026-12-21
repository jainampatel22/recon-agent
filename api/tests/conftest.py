import os
import sys
import warnings
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
os.environ.setdefault("MOCK_BASE_URL", "inprocess")
_DB = API.parent / "var" / "test-recon.db"
_DB.unlink(missing_ok=True)
os.environ["RECON_DB"] = str(_DB)
os.environ["SOURCE_BACKOFF_S"] = "0"
os.environ["DEMO_MODE"] = "1"
os.environ["RECON_DB_BUSY_TIMEOUT_MS"] = "300"  # keep the locked-database tests fast
warnings.filterwarnings("ignore")

DATASETS = API.parent / "evals" / "datasets"


@pytest.fixture(autouse=True)
def _no_bug(monkeypatch):
    monkeypatch.delenv("RECON_BUG", raising=False)
