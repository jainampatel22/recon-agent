"""Runs, actions and approvals survive a restart, and re-running a period is idempotent."""
from datetime import date

from fastapi.testclient import TestClient

from conftest import DATASETS
from recon.actions import ActionStore
from recon.agent import latest_run, run_agent
from recon.audit import AuditLog
from recon.config import load_customer
from recon.connectors.clients import PortalSources
from recon.connectors.mock_services import create_mock_app
from recon.db import Db

CONFIG = load_customer("neelgiri-threads")
AS_OF = date(2026, 12, 14)


def open_store(path):
    audit = AuditLog(Db(path))
    return audit, ActionStore(audit, CONFIG)


def run_once(audit, store):
    with TestClient(create_mock_app(DATASETS / "demo-week")) as http:
        return run_agent(PortalSources(http, "portal:demo-week"), AS_OF, CONFIG, audit, store)


def test_rerun_same_period_drafts_no_duplicates_and_keeps_decisions(tmp_path):
    audit, store = open_store(tmp_path / "r.db")
    first = run_once(audit, store)
    assert len(store.all()) == len(first.result.discrepancies) == 15
    pending = [a for a in store.all() if a.status == "pending_approval"]
    store.approve(pending[0].id, reviewer="asha")
    store.reject(pending[1].id, reviewer="asha", note="partner already credited")

    second = run_once(audit, store)
    assert second.run_id != first.run_id
    assert len(store.all()) == 15  # same actions, not 30
    assert store.get(pending[0].id).status == "executed"
    assert store.get(pending[1].id).status == "rejected"
    assert len(store.outbox()) == len([a for a in store.all() if a.status == "executed"])


def test_everything_survives_a_restart(tmp_path):
    path = tmp_path / "r.db"
    audit, store = open_store(path)
    run = run_once(audit, store)
    action = next(a for a in store.all() if a.status == "pending_approval")
    store.approve(action.id, reviewer="asha", note="checked")
    entries = len(audit.entries)

    audit2, store2 = open_store(path)  # a new process opening the same file
    assert len(audit2.entries) == entries and audit2.verify()
    again = latest_run(audit2.db, CONFIG.slug)
    assert again.run_id == run.run_id
    assert again.result == run.result and again.explanations == run.explanations
    assert store2.get(action.id).status == "executed"
    rows = audit2.db.all("SELECT reviewer, decision, note FROM approvals")
    assert [tuple(r) for r in rows] == [("asha", "approved", "checked")]


def test_hand_edited_pending_action_is_not_overwritten_by_a_rerun(tmp_path):
    audit, store = open_store(tmp_path / "r.db")
    run_once(audit, store)
    action = next(a for a in store.all() if a.status == "pending_approval")
    store.edit(action.id, reviewer="asha", amount_paise=action.amount_paise - 100)
    run_once(audit, store)
    assert store.get(action.id).amount_paise == action.amount_paise - 100
