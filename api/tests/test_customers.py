"""A second customer must run on config alone, with no code change."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conftest import DATASETS
from recon.actions import ActionStore
from recon.agent import run_agent
from recon.audit import AuditLog
from recon.config import ConfigError, CustomerConfig, list_customers, load_customer
from recon.connectors.clients import PortalSources
from recon.connectors.mock_services import create_mock_app

KESAR = DATASETS / "kesar-week"


def run_with(customer: str):
    config = load_customer(customer)
    audit = AuditLog()
    store = ActionStore(audit, config)
    with TestClient(create_mock_app(KESAR)) as http:
        run = run_agent(PortalSources(http), date(2026, 12, 14), config, audit, store)
    return run, store


def test_every_customer_file_is_valid():
    assert {"neelgiri-threads", "kesar-home"} <= set(list_customers())
    for slug in list_customers():
        load_customer(slug)


def test_second_customer_runs_on_config_alone():
    run, store = run_with("kesar-home")
    truth = {(t["kind"], t["key"]): t["money_at_risk_paise"] for t in json.loads((KESAR / "truth.json").read_text())}
    assert {(d.kind.value, d.key): d.money_at_risk_paise for d in run.result.discrepancies} == truth
    # Kesar's policy: every customer refund and every dispute goes to a human.
    assert all(a.status == "pending_approval" for a in store.all())
    assert "Kesar Home Supplies" in store.all()[0].message


def test_same_data_under_the_wrong_customer_gives_a_different_answer():
    run, _ = run_with("neelgiri-threads")
    found = {d.kind.value for d in run.result.discrepancies}
    assert "unknown_category" in found and "gateway_fee_mismatch" in found


def test_bad_config_fails_loudly():
    with pytest.raises(ConfigError):
        load_customer("no-such-customer")
    good = load_customer("kesar-home").model_dump()
    with pytest.raises(ValidationError):
        CustomerConfig(**{**good, "gateway_fee_bps": -5})
    with pytest.raises(ValidationError):
        CustomerConfig(**{**good, "sku_categories": {"X": "garden"}})
    with pytest.raises(ValidationError):
        CustomerConfig(**{**good, "surprise_field": 1})
