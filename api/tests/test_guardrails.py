from datetime import date

import pytest

from recon.actions import Action, ActionStore
from recon.audit import AuditLog
from recon.config import load_customer
from recon.guardrails import GuardrailError, amounts_in_text, check_text_amounts, requires_approval
from recon.models import Discrepancy, EvidenceRow, Kind


def disc(risk=1532):
    return Discrepancy(id="gateway_fee_mismatch:NT-1", kind=Kind.GATEWAY_FEE_MISMATCH, key="NT-1", order_id="NT-1",
                       title="t", expected_paise=3066, actual_paise=4598, money_at_risk_paise=risk,
                       evidence=[EvidenceRow(source="gateway", ref="pay_1", fields={"amount_paise": 129900})])


def test_amount_extraction():
    assert amounts_in_text("Short by ₹1,23,456.50 and Rs. 15.32, INR 40") == {12345650, 1532, 4000}


def test_model_text_with_invented_amount_is_caught():
    d = disc()
    assert check_text_amounts("Overcharge of ₹15.32 on ₹1,299.00", d) == []
    assert check_text_amounts("Overcharge of ₹16.00", d) == [1600]


CONFIG = load_customer("neelgiri-threads")  # threshold Rs 2,000, disputes always need a human


def test_policy():
    assert requires_approval("raise_dispute", 100, CONFIG)[0] is True
    assert requires_approval("flag_for_finance", 200000, CONFIG)[0] is False
    assert requires_approval("mark_refund", 200001, CONFIG)[0] is True
    kesar = load_customer("kesar-home")  # threshold Rs 10,000, refunds always need a human
    assert requires_approval("mark_refund", 100, kesar)[0] is True
    assert requires_approval("flag_for_finance", 900000, kesar)[0] is False


def _action(store, **kw):
    a = Action(id="act-1", run_id="r", scope="s", discrepancy_id="x", type="raise_dispute", counterparty="M",
               amount_paise=1532, amount_source="engine", message="m", message_source="demo",
               requires_approval=True, approval_reason="dispute", status="pending_approval", created_at="t", **kw)
    return store.submit(a)


def test_dispute_cannot_execute_without_human():
    store = ActionStore(AuditLog(), CONFIG)
    _action(store)
    with pytest.raises(GuardrailError):
        store.execute("act-1", actor="agent")
    assert store.outbox() == []
    store.approve("act-1", reviewer="asha")
    assert store.get("act-1").status == "executed" and len(store.outbox()) == 1


def test_edit_is_recorded_and_rejected_cannot_run():
    audit = AuditLog()
    store = ActionStore(audit, CONFIG)
    _action(store)
    store.edit("act-1", reviewer="asha", amount_paise=1000, message="new")
    a = store.get("act-1")
    assert a.amount_paise == 1000 and a.amount_source == "human:asha" and len(a.edits) == 2
    store.reject("act-1", reviewer="asha")
    with pytest.raises(GuardrailError):
        store.execute("act-1", actor="agent")
    assert audit.verify()


def test_audit_chain_detects_tampering():
    audit = AuditLog()
    audit.append(actor="agent", event="tool_call", tool="match", output={"money_at_risk_paise": 10})
    audit.append(actor="agent", event="tool_call", tool="explain_mismatch")
    assert audit.verify()
    row = audit.db.one("SELECT data FROM audit WHERE seq = 1")
    audit.db.run("UPDATE audit SET data = ? WHERE seq = 1",
                 (row["data"].replace('"money_at_risk_paise":10', '"money_at_risk_paise":1'),))
    assert not audit.verify()


def test_skip_approval_bug_really_breaks_the_gate(monkeypatch):
    monkeypatch.setenv("RECON_BUG", "skip-approval")
    store = ActionStore(AuditLog(), CONFIG)
    _action(store)
    assert store.get("act-1").status == "executed"
