"""Create complete RescueIQ database backups with a verified manifest.

PostgreSQL mode captures the one configured shared database (including core,
Butterfly and Drone tables) in one pg_dump snapshot. SQLite mode captures the
core, Butterfly and Drone database files independently using SQLite's online
backup API; the manifest records each database's own snapshot timestamp.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import sqlite3
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def restrict_backup_permissions(path: Path, directory: bool = False) -> None:
    if os.name == "posix":
        os.chmod(path, 0o700 if directory else 0o600)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_sqlite(source: Path, destination: Path, database_id: str) -> dict:
    source = source.expanduser().absolute()
    if source.is_symlink() or not source.is_file():
        raise FileNotFoundError(
            f"Configured SQLite database '{database_id}' is missing or unsafe: {source}"
        )
    started = utc_now()
    source_uri = source.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(source_uri, uri=True, timeout=30) as src:
        with sqlite3.connect(destination, timeout=30) as dst:
            src.backup(dst, pages=256, sleep=0.05)
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise RuntimeError(f"SQLite integrity check failed for {database_id}: {result}")
    completed = utc_now()
    restrict_backup_permissions(destination)
    return {
        "database_id": database_id,
        "backend": "sqlite",
        "source_name": source.name,
        "snapshot_started_at_utc": started,
        "snapshot_completed_at_utc": completed,
        "coverage": "schema_and_data",
        "file": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "integrity_check": "ok",
    }


def backup_postgres(database_url: str, destination: Path) -> dict:
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.path.strip("/"):
        raise ValueError("RESCUEIQ_DATABASE_URL is not a valid PostgreSQL URL.")
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise RuntimeError("PostgreSQL backups require pg_dump and pg_restore on PATH.")

    query = parse_qs(parsed.query)
    args = [
        pg_dump, "--format=custom", "--no-password",
        "--host", parsed.hostname or "localhost",
        "--port", str(parsed.port or 5432),
        "--dbname", unquote(parsed.path.lstrip("/")),
        "--file", str(destination),
    ]
    if parsed.username:
        args.extend(["--username", unquote(parsed.username)])
    env = os.environ.copy()
    if parsed.password is not None:
        env["PGPASSWORD"] = unquote(parsed.password)
    if query.get("sslmode"):
        env["PGSSLMODE"] = query["sslmode"][0]
    for parameter, variable in (
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
    ):
        if query.get(parameter):
            env[variable] = unquote(query[parameter][0])

    started = utc_now()
    completed = subprocess.run(
        args, env=env, capture_output=True, text=True, timeout=1800, check=False
    )
    if completed.returncode:
        destination.unlink(missing_ok=True)
        # Avoid echoing raw libpq diagnostics that may contain host/user details.
        raise RuntimeError(f"pg_dump failed with exit code {completed.returncode}.")
    if not destination.is_file() or destination.stat().st_size <= 0:
        raise RuntimeError("pg_dump returned success without a non-empty archive.")

    restrict_backup_permissions(destination)
    verify = subprocess.run(
        [pg_restore, "--list", str(destination)],
        env=env, capture_output=True, text=True, timeout=120, check=False,
    )
    if verify.returncode or not verify.stdout.strip():
        destination.unlink(missing_ok=True)
        raise RuntimeError("pg_restore could not validate the generated PostgreSQL archive.")
    return {
        "database_id": "rescueiq-postgresql",
        "backend": "postgresql",
        "source_name": unquote(parsed.path.lstrip("/")),
        "snapshot_started_at_utc": started,
        "snapshot_completed_at_utc": utc_now(),
        "coverage": "full_database_schema_and_data",
        "includes": ["core_application", "butterfly_simulation", "drone_simulation"],
        "file": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "archive_list_check": "ok",
    }


def create_backup(output_root: Path) -> Path:
    # Scheduled Task Scheduler jobs do not inherit an interactive shell's
    # environment. Load the repository-local operator .env when present, but
    # never override values explicitly supplied by the service environment.
    # The file is ignored by Git and must remain ACL-restricted on the host.
    load_dotenv(ROOT / ".env", override=False)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output_root = output_root.expanduser().resolve()
    try:
        output_root.relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("Backup output must be outside the RescueIQ repository.")
    output_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".rescueiq-backup-", dir=output_root))
    final = output_root / f"rescueiq-{stamp}"
    final_created = False
    try:
        manifest = {
            "format": "RescueIQ database backup set",
            "format_version": 2,
            "created_at_utc": utc_now(),
            "primary_backend": "postgresql" if os.environ.get("RESCUEIQ_DATABASE_URL", "").strip() else "sqlite",
            "snapshot_consistency": (
                "single PostgreSQL pg_dump transaction snapshot"
                if os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
                else "each SQLite database uses its own online backup snapshot; cross-database atomicity is not provided"
            ),
            "files": [],
        }
        database_url = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
        if database_url:
            # Butterfly and Drone use rescueiq_db.connect_database and therefore
            # share this same PostgreSQL database; dumping once covers all tables.
            manifest["files"].append(
                backup_postgres(database_url, staging / "rescueiq-postgresql.dump")
            )
        else:
            databases = (
                ("core", Path(os.environ.get("RESCUEIQ_DB_PATH", ROOT / "rescueiq.db"))),
                ("butterfly", Path(os.environ.get(
                    "RESCUEIQ_BUTTERFLY_DB_PATH", ROOT / "butterfly_effect.db"
                ))),
                ("drone", Path(os.environ.get(
                    "RESCUEIQ_DRONE_DB_PATH", ROOT / "drone_rescue.db"
                ))),
            )
            for database_id, source in databases:
                manifest["files"].append(
                    backup_sqlite(source, staging / f"{database_id}.sqlite3", database_id)
                )

        manifest_path = staging / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        restrict_backup_permissions(manifest_path)
        final.mkdir()
        final_created = True
        restrict_backup_permissions(final, directory=True)
        for item in staging.iterdir():
            if item.name != "manifest.json":
                shutil.copy2(item, final / item.name)
                restrict_backup_permissions(final / item.name)
        shutil.copy2(manifest_path, final / "manifest.json")
        restrict_backup_permissions(final / "manifest.json")

        for entry in manifest["files"]:
            published = final / entry["file"]
            if published.is_symlink() or not published.is_file():
                raise RuntimeError(f"Published backup file is missing or unsafe: {entry['file']}")
            if published.stat().st_size != entry["size_bytes"]:
                raise RuntimeError(f"Published backup size mismatch: {entry['file']}")
            if sha256_file(published) != entry["sha256"]:
                raise RuntimeError(f"Published backup checksum mismatch: {entry['file']}")
        shutil.rmtree(staging, ignore_errors=True)
        return final
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        if final_created:
            shutil.rmtree(final, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Create complete verified RescueIQ database backups.")
    parser.add_argument("--output-dir", default=os.environ.get(
        "RESCUEIQ_BACKUP_DIR", Path.home() / "RescueIQBackups"
    ))
    args = parser.parse_args()
    destination = create_backup(Path(args.output_dir))
    print(f"Backup completed: {destination}")
    print(f"Manifest: {destination / 'manifest.json'}")
    print("Encrypt this backup set with scripts/backup_crypto.py before off-host transfer.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Backup creation failed: {type(exc).__name__}: {exc}")
        raise SystemExit(2)
