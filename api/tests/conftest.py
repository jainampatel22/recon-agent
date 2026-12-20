import os
import sys
import warnings
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
os.environ.setdefault("MOCK_BASE_URL", "inprocess")
os.environ.setdefault("AUDIT_PATH", str(API.parent / "var" / "test-audit.jsonl"))
os.environ["DEMO_MODE"] = "1"
warnings.filterwarnings("ignore")

DATASETS = API.parent / "evals" / "datasets"


@pytest.fixture(autouse=True)
def _no_bug(monkeypatch):
    monkeypatch.delenv("RECON_BUG", raising=False)
