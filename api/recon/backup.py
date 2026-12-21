"""Back up, check and restore the SQLite database. Stdlib only, so the VM needs no sqlite3 CLI.

    python -m recon.backup create  --db var/recon.db --dir var/backups --keep 14
    python -m recon.backup check   --db var/recon.db
    python -m recon.backup restore var/backups/recon-20261221T101500Z.db --db var/recon.db

`create` uses SQLite's online backup, so it is safe while the API is running.
`restore` must run with the API stopped. It checks the backup first, and moves the
current file aside instead of deleting it, so a bad restore can be undone.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "var" / "recon.db"


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def integrity(path: Path) -> str:
    """'ok', or SQLite's description of what is wrong."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            return conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return str(exc)


def counts(path: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("runs", "actions", "approvals", "outbox", "audit")}
    finally:
        conn.close()


def create(db: Path, out_dir: Path, keep: int = 14) -> Path:
    if not db.exists():
        raise SystemExit(f"no database at {db}")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"recon-{_stamp()}.db"
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    result = integrity(target)
    if result != "ok":
        target.unlink()
        raise SystemExit(f"backup failed its integrity check ({result}); source may be damaged: {db}")
    for old in sorted(out_dir.glob("recon-*.db"))[:-keep]:
        old.unlink()
    return target


def restore(backup: Path, db: Path) -> Path | None:
    result = integrity(backup)
    if result != "ok":
        raise SystemExit(f"refusing to restore: {backup} failed its integrity check ({result})")
    aside = None
    if db.exists():
        aside = db.with_name(f"{db.name}.before-restore-{_stamp()}")
        shutil.move(db, aside)
    for suffix in ("-wal", "-shm", "-journal"):  # leftovers belong to the old file
        side = db.with_name(db.name + suffix)
        if side.exists():
            shutil.move(side, aside.with_name(aside.name + suffix) if aside else side.with_suffix(".orphan"))
    tmp = db.with_name(db.name + ".restoring")
    shutil.copyfile(backup, tmp)
    os.replace(tmp, db)
    return aside


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m recon.backup")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--dir", type=Path, default=DEFAULT_DB.parent / "backups")
    c.add_argument("--keep", type=int, default=14)
    r = sub.add_parser("restore")
    r.add_argument("file", type=Path)
    sub.add_parser("check")
    for s in (c, r, sub.choices["check"]):
        s.add_argument("--db", type=Path, default=Path(os.environ.get("RECON_DB", DEFAULT_DB)))
    a = p.parse_args(argv)

    if a.cmd == "create":
        target = create(a.db, a.dir, a.keep)
        print(f"backup ok: {target} {counts(target)}")
    elif a.cmd == "check":
        result = integrity(a.db)
        print(f"{a.db}: {result}" + (f" {counts(a.db)}" if result == "ok" else ""))
        return 0 if result == "ok" else 1
    else:
        aside = restore(a.file, a.db)
        print(f"restored {a.file} -> {a.db} {counts(a.db)}" + (f"; previous file kept at {aside}" if aside else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
