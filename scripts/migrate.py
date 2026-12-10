"""Copy existing DAYFRAME data into the cloud database — nothing is lost or re-keyed.

Usage (from the project folder):
    python scripts/migrate.py --from data/dayframe.db           --to "postgresql://...neon.tech/neondb?sslmode=require"
    python scripts/migrate.py --from dayframe-backup-2026-12-10.json --to "$DATABASE_URL"

Safety:
- Refuses to write into a database that already has tasks, unless you pass --replace.
- Runs in one transaction: it either copies everything or nothing.
- Task ids, history and settings are preserved exactly; it verifies row counts afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dayframe.db.database import DatabaseError, connect  # noqa: E402
from dayframe.db.repository import Repository  # noqa: E402

TABLES = ("tasks", "audit_log", "inbox_items", "settings", "plan_runs")


def load_source(src: str) -> dict:
    path = Path(src)
    if not path.exists():
        sys.exit(f"Source not found: {src}")
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != "dayframe-backup":
            sys.exit("That JSON file is not a DAYFRAME backup.")
        return data
    return Repository(connect(str(path))).export_json()


def migrate(src: str, target: str, replace: bool = False) -> dict[str, int]:
    data = load_source(src)
    dest = Repository(connect(target))
    existing = len(dest.list_tasks())
    if existing and not replace:
        raise SystemExit(f"Target already has {existing} task(s). Re-run with --replace to overwrite it.")
    counts = dest.import_json(data)
    for table in TABLES:
        n = len(dest.db.execute(f"SELECT id FROM {table}" if table != "settings" else "SELECT key FROM settings").fetchall())
        if n != counts.get(table, 0):
            raise SystemExit(f"Verification failed for {table}: expected {counts.get(table)}, found {n}")
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help="SQLite .db file or JSON backup")
    ap.add_argument("--to", dest="target", default=os.environ.get("DATABASE_URL"), help="postgres URL (default: $DATABASE_URL)")
    ap.add_argument("--replace", action="store_true", help="overwrite a target that already has data")
    args = ap.parse_args()
    if not args.target:
        sys.exit("Give --to or set DATABASE_URL.")
    try:
        counts = migrate(args.src, args.target, args.replace)
    except DatabaseError as exc:
        sys.exit(f"Migration failed, nothing was written: {exc}")
    print("Migrated and verified:", ", ".join(f"{k}={v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
