"""Backup and restore round trip, and refusing a damaged backup."""
import pytest

from recon.agent import latest_run
from recon.backup import counts, create, integrity, restore
from recon.db import Db
from test_persistence import open_store, run_once


def _seed(path):
    audit, store = open_store(path)
    run = run_once(audit, store)
    audit.db.conn.close()
    return run


def test_backup_then_restore_brings_the_data_back(tmp_path):
    db = tmp_path / "recon.db"
    run = _seed(db)
    before = counts(db)
    backup = create(db, tmp_path / "backups")
    assert integrity(backup) == "ok" and counts(backup) == before

    db.write_bytes(b"not a database" * 100)  # the live file is ruined
    assert integrity(db) != "ok"
    aside = restore(backup, db)
    assert aside is not None and aside.exists()  # the ruined file is kept, not deleted
    assert integrity(db) == "ok" and counts(db) == before
    assert latest_run(Db(db), "neelgiri-threads").run_id == run.run_id


def test_restore_refuses_a_damaged_backup(tmp_path):
    db = tmp_path / "recon.db"
    _seed(db)
    bad = tmp_path / "bad.db"
    bad.write_bytes(db.read_bytes()[:4096] + b"\x00" * 4096)
    with pytest.raises(SystemExit, match="integrity"):
        restore(bad, db)
    assert integrity(db) == "ok"  # the live file was not touched


def test_old_backups_are_pruned(tmp_path):
    db = tmp_path / "recon.db"
    _seed(db)
    for i in range(3):
        (tmp_path / "backups").mkdir(exist_ok=True)
        (tmp_path / "backups" / f"recon-2026010{i}T000000Z.db").write_bytes(b"")
    create(db, tmp_path / "backups", keep=2)
    assert len(list((tmp_path / "backups").glob("recon-*.db"))) == 2
