"""On Vercel the API keeps SQLite in /tmp, calls the mock portals in-process and seeds the demo run at startup."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1]

PROBE = """
import json
from fastapi.testclient import TestClient
import recon.main as m
c = TestClient(m.app)
h = c.get('/api/health').json()
r = c.get('/api/runs/latest').json()
print(json.dumps({'db': m.DB.path, 'mock': m.MOCK_BASE_URL, 'public_demo': h['public_demo'], 'status': h['status'],
                  'llm': h['llm'], 'writer': r['writer'], 'mismatches': r['summary']['discrepancies'],
                  'risk': r['summary']['money_at_risk_paise']}))
"""


def test_vercel_mode_uses_tmp_and_seeds_on_cold_start():
    shutil.rmtree("/tmp/recon-agent", ignore_errors=True)
    env = {k: v for k, v in os.environ.items()
           if k not in ("RECON_DB", "MOCK_BASE_URL", "OPENROUTER_API_KEY", "OPENAI_API_KEY")}
    env.update(VERCEL="1", DEMO_MODE="")
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=API, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["db"] == "/tmp/recon-agent/recon.db" and got["mock"] == "inprocess"
    assert got["public_demo"] is True and got["status"] == "ok"  # the seed run exists before the first request
    assert got["llm"] == {"mode": "demo", "provider": None, "model": None}
    assert got["writer"] == "demo" and got["mismatches"] == 15 and got["risk"] == 1407528


def test_two_instances_seed_the_same_action_ids():
    """Each serverless instance has its own /tmp database. Stable action ids let an approval land on any of them."""
    from datetime import date

    from fastapi.testclient import TestClient

    from conftest import DATASETS
    from recon.actions import ActionStore
    from recon.agent import run_agent
    from recon.audit import AuditLog
    from recon.config import load_customer
    from recon.connectors.clients import PortalSources
    from recon.connectors.mock_services import create_mock_app
    from recon.llm import TemplateWriter

    config = load_customer("neelgiri-threads")
    ids = []
    for _ in range(2):
        audit = AuditLog()
        store = ActionStore(audit, config)
        with TestClient(create_mock_app(DATASETS / "demo-week")) as http:
            run = run_agent(PortalSources(http, "portal:demo-week"), date(2026, 12, 14), config, audit, store,
                            TemplateWriter(config.name))
        ids.append(sorted(a.id for a in store.all(run.scope)))
    assert len(ids[0]) == 15 and ids[0] == ids[1]
