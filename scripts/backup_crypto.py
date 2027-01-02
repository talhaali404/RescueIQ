"""Authenticated RescueIQ backup envelope (RIBK).

RIBK v1 layout:
    magic[8] | header_length[4, big-endian] | canonical JSON header | ciphertext | tag[16]
The complete header is AES-256-GCM additional authenticated data. Ciphertext is a
single encrypted TAR archive containing one already-verified backup directory.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"RSCIQBK1"
FORMAT_VERSION = 1
NONCE_BYTES = 12
TAG_BYTES = 16
HEADER_LIMIT = 64 * 1024
CHUNK_SIZE = 1024 * 1024


def _read_key(key_file: Path | None) -> bytes:
    raw = os.environ.get("RESCUEIQ_BACKUP_ENCRYPTION_KEY", "").strip()
    if key_file is not None:
        if raw:
            raise ValueError("Use either the key environment variable or --key-file, not both.")
        if key_file.is_symlink() or not key_file.is_file():
            raise FileNotFoundError("Encryption key file is missing or unsafe.")
        if os.name == "posix" and stat.S_IMODE(key_file.stat().st_mode) & 0o077:
            raise PermissionError("Encryption key file must not be accessible by group or other users.")
        raw = key_file.read_text(encoding="ascii").strip()
    if not raw:
        raise ValueError("Set RESCUEIQ_BACKUP_ENCRYPTION_KEY or provide --key-file.")
    try:
        key = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValueError("Backup key must be valid Base64.") from exc
    if len(key) != 32:
        raise ValueError("Backup key must decode to exactly 32 bytes (AES-256).")
    return key


def _key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:16]


def _canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _atomic_publish(temp_path: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Refusing to replace existing output: {destination}")
    # Hard-link creation is atomic and fails if the destination already exists.
    # Both paths are in the same directory/filesystem.
    os.link(temp_path, destination)
    temp_path.unlink()


def _create_tar(source: Path, archive_path: Path) -> None:
    source = source.expanduser().resolve()
    if source.is_symlink() or not source.is_dir():
        raise ValueError("Backup input must be a regular completed backup directory.")
    from scripts.verify_backups import verify_backup
    verify_backup(source)
    with tarfile.open(archive_path, "w", format=tarfile.PAX_FORMAT) as archive:
        for item in sorted(source.iterdir(), key=lambda p: p.name):
            if item.is_symlink() or not item.is_file():
                raise ValueError("Backup sets may contain regular files only.")
            archive.add(item, arcname=item.name, recursive=False)


def encrypt_backup(source: Path, destination: Path, key: bytes) -> Path:
    source = source.expanduser()
    if source.is_symlink():
        raise ValueError("Backup input directory must not be a symlink.")
    source = source.resolve()
    destination = destination.expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Encrypted backup output already exists; refusing replacement.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    output_parent = destination.parent.resolve()
    try:
        output_parent.relative_to(source)
    except ValueError:
        pass
    else:
        raise ValueError("Encrypted backup must be outside the plaintext backup directory.")
    try:
        output_parent.relative_to(Path(__file__).resolve().parents[1])
    except ValueError:
        pass
    else:
        raise ValueError("Encrypted backup output must be outside the RescueIQ repository.")
    temp_archive = None
    temp_output = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".rescueiq-plain-", suffix=".tar",
                                         dir=destination.parent, delete=False) as handle:
            temp_archive = Path(handle.name)
        _create_tar(source, temp_archive)
        plain_size = temp_archive.stat().st_size
        plain_digest = hashlib.sha256()
        with temp_archive.open("rb") as stream:
            for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
                plain_digest.update(chunk)
        nonce = secrets.token_bytes(NONCE_BYTES)
        header = {
            "format": "RIBK",
            "version": FORMAT_VERSION,
            "algorithm": "AES-256-GCM",
            "key_id": _key_id(key),
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "archive_format": "tar",
            "plaintext_size": plain_size,
            "plaintext_sha256": plain_digest.hexdigest(),
            "nonce": base64.b64encode(nonce).decode("ascii"),
        }
        header_bytes = _canonical_json(header)
        if len(header_bytes) > HEADER_LIMIT:
            raise ValueError("Backup encryption header exceeds supported size.")
        with tempfile.NamedTemporaryFile(prefix=".rescueiq-encrypted-", suffix=".partial",
                                         dir=destination.parent, delete=False) as handle:
            temp_output = Path(handle.name)
            handle.write(MAGIC)
            handle.write(len(header_bytes).to_bytes(4, "big"))
            handle.write(header_bytes)
            encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
            encryptor.authenticate_additional_data(header_bytes)
            with temp_archive.open("rb") as source_stream:
                for chunk in iter(lambda: source_stream.read(CHUNK_SIZE), b""):
                    handle.write(encryptor.update(chunk))
            handle.write(encryptor.finalize())
            handle.write(encryptor.tag)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            os.chmod(temp_output, 0o600)
        _atomic_publish(temp_output, destination)
        return destination
    finally:
        for candidate in (temp_archive, temp_output):
            if candidate and candidate.exists():
                try:
                    candidate.unlink()
                except OSError:
                    pass


def _read_header(stream) -> tuple[dict, bytes]:
    if stream.read(len(MAGIC)) != MAGIC:
        raise ValueError("Not a RescueIQ encrypted backup (RIBK) file.")
    raw_length = stream.read(4)
    if len(raw_length) != 4:
        raise ValueError("Encrypted backup header is truncated.")
    length = int.from_bytes(raw_length, "big")
    if not 2 <= length <= HEADER_LIMIT:
        raise ValueError("Encrypted backup header length is invalid.")
    header_bytes = stream.read(length)
    if len(header_bytes) != length:
        raise ValueError("Encrypted backup header is truncated.")
    try:
        header = json.loads(header_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Encrypted backup header is malformed.") from exc
    if (not isinstance(header, dict) or header.get("format") != "RIBK"
            or isinstance(header.get("version"), bool) or header.get("version") != FORMAT_VERSION):
        raise ValueError("Encrypted backup format version is unsupported.")
    if header.get("algorithm") != "AES-256-GCM" or header.get("archive_format") != "tar":
        raise ValueError("Encrypted backup algorithm or archive format is unsupported.")
    try:
        nonce = base64.b64decode(header["nonce"], validate=True)
    except Exception as exc:
        raise ValueError("Encrypted backup nonce is invalid.") from exc
    if len(nonce) != NONCE_BYTES:
        raise ValueError("Encrypted backup nonce has an invalid length.")
    size = header.get("plaintext_size")
    digest = header.get("plaintext_sha256")
    if (not isinstance(size, int) or isinstance(size, bool) or size < 1
            or not isinstance(digest, str) or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)):
        raise ValueError("Encrypted backup integrity metadata is invalid.")
    return header, header_bytes


def _safe_extract_verified_tar(archive_path: Path, destination: Path) -> None:
    from scripts.verify_backups import verify_backup
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Restore destination already exists; refusing to overwrite.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".rescueiq-decrypted-", dir=destination.parent))
    destination_created = False
    try:
        with tarfile.open(archive_path, "r:") as archive:
            members = archive.getmembers()
            if not members or len(members) > 32:
                raise ValueError("Decrypted backup archive has an invalid file count.")
            names = set()
            for member in members:
                name = member.name
                if (not name or name in {".", ".."} or Path(name).name != name
                        or name in names or not member.isfile() or member.issym()
                        or member.islnk() or member.size < 0):
                    raise ValueError("Decrypted archive contains an unsafe path or entry.")
                names.add(name)
            for member in members:
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise ValueError("Decrypted archive contains an unreadable file.")
                target = staging / member.name
                with target.open("xb") as output:
                    shutil.copyfileobj(extracted, output, CHUNK_SIZE)
            verify_backup(staging)
        # Publish only after authentication and full verification. Copy the
        # manifest last so incomplete directories are not mistaken for backups;
        # avoid directory rename for Windows security-filter compatibility.
        destination.mkdir()
        destination_created = True
        for item in staging.iterdir():
            if item.name != "manifest.json":
                shutil.copy2(item, destination / item.name)
        shutil.copy2(staging / "manifest.json", destination / "manifest.json")
    except Exception:
        if destination_created:
            shutil.rmtree(destination, ignore_errors=True)
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def decrypt_backup(source: Path, destination: Path, key: bytes) -> Path:
    source = source.expanduser()
    if source.is_symlink():
        raise FileNotFoundError("Encrypted backup must not be a symlink.")
    source = source.resolve()
    destination = destination.expanduser().absolute()
    if not source.is_file():
        raise FileNotFoundError("Encrypted backup must be a regular non-symlink file.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Restore destination already exists; refusing overwrite.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream:
        header, header_bytes = _read_header(stream)
        if header.get("key_id") != _key_id(key):
            raise ValueError("The supplied key does not match this backup's key identifier.")
        file_size = source.stat().st_size
        cipher_offset = len(MAGIC) + 4 + len(header_bytes)
        encrypted_size = file_size - cipher_offset - TAG_BYTES
        if encrypted_size != header["plaintext_size"] or encrypted_size < 1:
            raise ValueError("Encrypted backup size metadata is inconsistent.")
        stream.seek(file_size - TAG_BYTES)
        tag = stream.read(TAG_BYTES)
        stream.seek(cipher_offset)
        nonce = base64.b64decode(header["nonce"], validate=True)
        decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        decryptor.authenticate_additional_data(header_bytes)
        with tempfile.NamedTemporaryFile(prefix=".rescueiq-authenticated-", suffix=".tar",
                                         dir=destination.parent, delete=False) as handle:
            temp_archive = Path(handle.name)
            digest = hashlib.sha256()
            total = 0
            try:
                remaining = encrypted_size
                while remaining:
                    chunk = stream.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise ValueError("Encrypted backup is truncated.")
                    remaining -= len(chunk)
                    plain = decryptor.update(chunk)
                    if plain:
                        handle.write(plain)
                        digest.update(plain)
                        total += len(plain)
                final = decryptor.finalize()
                if final:
                    handle.write(final)
                    digest.update(final)
                    total += len(final)
                handle.flush()
                os.fsync(handle.fileno())
            except Exception:
                handle.close()
                temp_archive.unlink(missing_ok=True)
                raise
        try:
            if total != header["plaintext_size"] or digest.hexdigest() != header["plaintext_sha256"]:
                raise ValueError("Authenticated backup plaintext metadata does not match.")
            _safe_extract_verified_tar(temp_archive, destination)
        finally:
            temp_archive.unlink(missing_ok=True)
    return destination


def generate_key(destination: Path) -> Path:
    destination = destination.expanduser().absolute()
    try:
        destination.parent.resolve().relative_to(Path(__file__).resolve().parents[1])
    except ValueError:
        pass
    else:
        raise ValueError("Recovery key files must be stored outside the RescueIQ repository.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    encoded = base64.b64encode(secrets.token_bytes(32)).decode("ascii") + "\n"
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix":
            os.chmod(destination, 0o600)
        elif os.name == "nt":
            username = os.environ.get("USERNAME", "").strip()
            if not username:
                raise RuntimeError("Cannot identify the current Windows account for key ACL setup.")
            subprocess.run(["icacls", str(destination), "/inheritance:r",
                            "/grant:r", f"{username}:(R)"], capture_output=True,
                           text=True, check=True, timeout=30)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description="Encrypt or recover RescueIQ database backup sets.")
    commands = parser.add_subparsers(dest="command", required=True)
    key_cmd = commands.add_parser("generate-key", help="Create a new 256-bit key without overwriting an existing file.")
    key_cmd.add_argument("--output", required=True)
    enc = commands.add_parser("encrypt", help="Verify and AES-256-GCM encrypt one backup directory.")
    enc.add_argument("backup_dir")
    enc.add_argument("encrypted_file")
    enc.add_argument("--key-file")
    dec = commands.add_parser("decrypt", help="Authenticate, decrypt and verify into a new directory.")
    dec.add_argument("encrypted_file")
    dec.add_argument("restore_directory")
    dec.add_argument("--key-file")
    args = parser.parse_args()
    if args.command == "generate-key":
        print(f"Created a new recovery key file: {generate_key(Path(args.output))}")
        return 0
    key_path = Path(args.key_file).expanduser().resolve() if args.key_file else None
    if key_path is not None:
        if args.command == "encrypt":
            source_dir = Path(args.backup_dir).expanduser().resolve()
            encrypted_parent = Path(args.encrypted_file).expanduser().absolute().parent.resolve()
            protected_locations = (source_dir, source_dir.parent.resolve(), encrypted_parent)
        else:
            encrypted_source = Path(args.encrypted_file).expanduser().resolve()
            protected_locations = (encrypted_source.parent.resolve(),)
        for protected in protected_locations:
            try:
                key_path.relative_to(protected)
            except ValueError:
                continue
            raise ValueError("Recovery key file must be stored separately from backup and encrypted-output locations.")
    key = _read_key(key_path)
    if args.command == "encrypt":
        result = encrypt_backup(Path(args.backup_dir), Path(args.encrypted_file), key)
        print(f"Encrypted backup created: {result}")
        return 0
    result = decrypt_backup(Path(args.encrypted_file), Path(args.restore_directory), key)
    print(f"Authenticated backup decrypted and verified: {result}")
    print("Database restoration is a separate, explicit operation.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Backup crypto operation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
