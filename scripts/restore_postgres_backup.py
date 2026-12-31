"""Restore a verified PostgreSQL archive into an explicitly named empty database.

This tool never drops objects, creates databases, uses --clean or targets the
configured live application database. The operator must provision an isolated,
empty recovery database first and pass its exact name as confirmation.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg
from scripts.verify_backups import verify_backup
from scripts.backup_inventory import append_recovery_audit


def _database_identity(url: str) -> tuple[str, str, int, str]:
    parsed = urlsplit(url)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise ValueError("A valid PostgreSQL connection URL is required.")
    return (
        parsed.hostname.lower(),
        unquote(parsed.username or ""),
        parsed.port or 5432,
        unquote(parsed.path.lstrip("/")),
    )


def restore_postgres_backup(backup_dir: Path, target_url: str, confirmed_name: str) -> dict:
    backup_dir = backup_dir.expanduser().resolve()
    verified = verify_backup(backup_dir)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest.get("files", [])
    if len(entries) != 1 or entries[0].get("backend") != "postgresql":
        raise ValueError("The selected backup is not a single PostgreSQL backup set.")
    entry = entries[0]
    if verified != [entry.get("file")]:
        raise ValueError("PostgreSQL backup verification did not cover the expected archive.")

    target = _database_identity(target_url)
    source_name = entry.get("source_name")
    if not isinstance(source_name, str) or not source_name:
        raise ValueError("Backup manifest does not identify its source database.")
    if target[3] != confirmed_name:
        raise ValueError("Confirmation name does not exactly match the target database.")
    if target[3] == source_name:
        raise PermissionError("Refusing to restore into the source database name.")
    configured_live = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
    if configured_live:
        live = _database_identity(configured_live)
        # Username is not database identity: the same database can be reached
        # with multiple roles. Refuse matching host/port/database even when the
        # restore URL uses a different PostgreSQL username.
        if target[0] == live[0] and target[2] == live[2] and target[3] == live[3]:
            raise PermissionError("Refusing to restore into the configured live RescueIQ database.")

    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("PostgreSQL restore requires pg_restore on PATH.")
    archive = backup_dir / entry["file"]
    listed = subprocess.run(
        [pg_restore, "--list", str(archive)], capture_output=True,
        text=True, timeout=120, check=False,
    )
    if listed.returncode or not listed.stdout.strip():
        raise ValueError("PostgreSQL archive listing verification failed.")

    # Verify the destination is empty before starting. This is a read-only check.
    with psycopg.connect(target_url, connect_timeout=5, autocommit=True) as db:
        rows = db.execute("""
            SELECT EXISTS (
                SELECT 1
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                  AND n.nspname NOT LIKE 'pg_toast%'
                UNION ALL
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                  AND n.nspname NOT LIKE 'pg_toast%'
                UNION ALL
                SELECT 1
                FROM pg_type t
                JOIN pg_namespace n ON n.oid = t.typnamespace
                WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                  AND n.nspname NOT LIKE 'pg_toast%'
                UNION ALL
                SELECT 1
                FROM pg_namespace
                WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'public')
                  AND nspname NOT LIKE 'pg_toast%'
            )
        """).fetchone()
        if not rows or rows[0]:
            raise RuntimeError("Target database contains user objects; restore was refused.")

    # No --clean/--create is used. A single transaction ensures a failed
    # restore rolls back instead of leaving a partially populated target.
    parsed_target = urlsplit(target_url)
    restore_env = os.environ.copy()
    if parsed_target.password is not None:
        restore_env["PGPASSWORD"] = unquote(parsed_target.password)
    from urllib.parse import parse_qs
    target_query = parse_qs(parsed_target.query)
    if target_query.get("sslmode"):
        restore_env["PGSSLMODE"] = target_query["sslmode"][0]
    for parameter, variable in (
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
    ):
        if target_query.get(parameter):
            restore_env[variable] = unquote(target_query[parameter][0])
    restore_args = [
        pg_restore, "--exit-on-error", "--single-transaction",
        "--no-owner", "--no-privileges",
        "--host", parsed_target.hostname or "localhost",
        "--port", str(parsed_target.port or 5432),
        "--dbname", target[3], str(archive),
    ]
    if parsed_target.username:
        restore_args.extend(["--username", unquote(parsed_target.username)])
    completed = subprocess.run(
        restore_args, env=restore_env, capture_output=True,
        text=True, timeout=7200, check=False,
    )
    if completed.returncode:
        raise RuntimeError(
            f"PostgreSQL restore failed with exit code {completed.returncode}; "
            "the single-transaction restore was requested to roll back."
        )
    return {
        "event": "postgres_restore_completed",
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "backup_created_at_utc": manifest.get("created_at_utc"),
        "target_database": target[3],
        "archive": entry["file"],
        "archive_sha256": entry["sha256"],
        "restore_mode": "existing_empty_database_single_transaction",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore PostgreSQL backup into a new empty recovery database.")
    parser.add_argument("backup_dir")
    parser.add_argument("--target-database-url", required=True)
    parser.add_argument("--confirm-target", required=True,
                        help="Exact target database name; must match the URL database name.")
    parser.add_argument("--audit-file", required=True,
                        help="New local audit JSON path; existing files are never overwritten.")
    args = parser.parse_args()
    audit_path = Path(args.audit_file).expanduser().absolute()
    if audit_path.exists() or audit_path.is_symlink():
        raise FileExistsError("Audit file already exists; choose a new path.")
    operation_id = __import__("uuid").uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    append_recovery_audit({"event":"postgres_restore_started","operation_id":operation_id,"backup_id":Path(args.backup_dir).name,"requested_database":args.confirm_target,"started_at_utc":started_at,"outcome":"STARTED","integrity_verification":"PENDING","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"PENDING","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
    event = restore_postgres_backup(
        Path(args.backup_dir), args.target_database_url, args.confirm_target
    )
    event.update({"operation_id":operation_id,"started_at_utc":started_at,"outcome":"SUCCESS","integrity_verification":"SUCCESS","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"SUCCESS","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
    append_recovery_audit(event)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(audit_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(event, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"PostgreSQL restore completed into isolated empty database: {event['target_database']}")
    print(f"Recovery audit record: {audit_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        try:
            append_recovery_audit({"event":"postgres_restore_failed","operation_id":locals().get("operation_id"),"backup_id":Path(locals().get("args").backup_dir).name if locals().get("args") else None,"requested_database":locals().get("args").confirm_target if locals().get("args") else None,"failed_at_utc":datetime.now(timezone.utc).isoformat(),"outcome":"FAILED","failure_reason":f"{type(exc).__name__}: {exc}"[:500],"integrity_verification":"FAILED_OR_UNKNOWN","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"FAILED_OR_UNKNOWN","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
        except Exception:
            pass
        print(f"PostgreSQL restore refused or failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
