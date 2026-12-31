"""Create verified, point-in-time RescueIQ database backups.

SQLite databases are copied with SQLite's online backup API. When the primary
backend is PostgreSQL, pg_dump creates a custom-format dump and pg_restore
validates its archive directory. No database credentials are written to disk.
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


ROOT = Path(__file__).resolve().parents[1]


def restrict_backup_permissions(path: Path, directory: bool = False) -> None:
    """Limit backup artifacts to the service account on POSIX hosts."""
    if os.name == "posix":
        os.chmod(path, 0o700 if directory else 0o600)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_sqlite(source: Path, destination: Path) -> dict:
    if not source.is_file():
        raise FileNotFoundError(f"Required SQLite database not found: {source}")
    source_uri = source.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(source_uri, uri=True, timeout=30) as src:
        with sqlite3.connect(destination, timeout=30) as dst:
            src.backup(dst, pages=256, sleep=0.05)
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise RuntimeError(f"SQLite integrity check failed for {source.name}: {result}")
    restrict_backup_permissions(destination)
    return {
        "backend": "sqlite",
        "source_name": source.name,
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
    sslmode = query.get("sslmode", [])
    if sslmode:
        env_sslmode = sslmode[0]
    # libpq SSL settings are supplied through PGSSL* environment variables below;
    # pg_dump does not expose --sslrootcert/--sslcert/--sslkey CLI switches.

    env = os.environ.copy()
    if parsed.password is not None:
        env["PGPASSWORD"] = unquote(parsed.password)
    if sslmode:
        env["PGSSLMODE"] = env_sslmode
    for parameter, variable in (
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
    ):
        if query.get(parameter):
            env[variable] = unquote(query[parameter][0])
    completed = subprocess.run(args, env=env, capture_output=True, text=True, timeout=1800)
    if completed.returncode:
        raise RuntimeError("pg_dump failed: " + (completed.stderr.strip()[-2000:] or "unknown error"))

    restrict_backup_permissions(destination)
    verify = subprocess.run(
        [pg_restore, "--list", str(destination)],
        env=env, capture_output=True, text=True, timeout=120,
    )
    if verify.returncode or not verify.stdout.strip():
        raise RuntimeError("pg_restore could not validate the generated PostgreSQL archive.")

    return {
        "backend": "postgresql",
        "file": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "archive_list_check": "ok",
    }


def create_backup(output_root: Path) -> Path:
    # Include microseconds so two runs in the same second never target the same folder.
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
            "format_version": 1,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "files": [],
        }
        database_url = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
        if database_url:
            manifest["files"].append(
                backup_postgres(database_url, staging / "primary-postgres.dump")
            )
        else:
            primary = Path(os.environ.get("RESCUEIQ_DB_PATH", ROOT / "rescueiq.db"))
            manifest["files"].append(backup_sqlite(primary, staging / "primary.sqlite3"))

        side_databases = (
            ("butterfly", Path(os.environ.get(
                "RESCUEIQ_BUTTERFLY_DB_PATH", ROOT / "butterfly_effect.db"
            ))),
            ("drone", Path(os.environ.get(
                "RESCUEIQ_DRONE_DB_PATH", ROOT / "drone_rescue.db"
            ))),
        )
        for label, source in side_databases:
            manifest["files"].append(
                backup_sqlite(source, staging / f"{label}.sqlite3")
            )

        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        restrict_backup_permissions(staging / "manifest.json")
        # Avoid directory rename on Windows; security filters may deny os.rename
        # even when creating and copying files is allowed. Publish the manifest last
        # so an incomplete backup is never treated as a completed backup.
        final.mkdir()
        final_created = True
        restrict_backup_permissions(final, directory=True)
        for item in staging.iterdir():
            if item.name != "manifest.json":
                shutil.copy2(item, final / item.name)
                restrict_backup_permissions(final / item.name)
        shutil.copy2(staging / "manifest.json", final / "manifest.json")
        restrict_backup_permissions(final / "manifest.json")

        # Verify the published copies, not only the staging artifacts. The
        # manifest is published last so consumers never see a partial backup.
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
    parser = argparse.ArgumentParser(description="Create verified RescueIQ database backups.")
    parser.add_argument("--output-dir", default=os.environ.get(
        "RESCUEIQ_BACKUP_DIR", Path.home() / "RescueIQBackups"
    ))
    args = parser.parse_args()
    destination = create_backup(Path(args.output_dir))
    print(f"Backup completed: {destination}")
    print(f"Manifest: {destination / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
