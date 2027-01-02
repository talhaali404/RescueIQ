"""Shared claim-fenced evidence rescan implementation and bounded CLI batch.

The CLI supports operator-controlled development/staging batches:
    python scripts/rescan_organization_evidence.py --limit 50 --stale-days 30

The Vercel cloud scheduler imports rescan_one() and invokes at most one record
per request to remain within the serverless execution budget. The worker only
rechecks UNKNOWN evidence and stale CLEAN evidence. QUARANTINED files remain
blocked and require an explicit administrator rescan.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import logging
import uuid
from datetime import datetime, timedelta, timezone

import app as rescueiq
import organization_network as network


logger = logging.getLogger("rescueiq.evidence_rescan")


def rescan_one(evidence_id: int) -> str:
    """Claim, verify, scan, and persist one evidence record safely."""
    scan_token = uuid.uuid4().hex
    now = rescueiq.utc_text()
    claim_expired_before = rescueiq.utc_text(
        datetime.now(timezone.utc) - timedelta(minutes=15)
    )
    with rescueiq.connect() as db:
        evidence = db.execute(
            """
            SELECT id, organization_id, object_key, content_type, size_bytes, sha256, status
            FROM organization_evidence
            WHERE id=? AND scan_status IN ('UNKNOWN', 'CLEAN')
              AND (scan_token IS NULL OR scan_claimed_at IS NULL OR scan_claimed_at<?)
            """,
            (evidence_id, claim_expired_before),
        ).fetchone()
        if not evidence:
            return "SKIPPED"
        claimed = db.execute(
            """
            UPDATE organization_evidence
            SET scan_status='UNKNOWN', scanned_at=NULL, scan_token=?, scan_claimed_at=?
            WHERE id=? AND scan_status IN ('UNKNOWN', 'CLEAN')
              AND (scan_token IS NULL OR scan_claimed_at IS NULL OR scan_claimed_at<?)
            """,
            (scan_token, now, evidence_id, claim_expired_before),
        )
        if claimed.rowcount != 1:
            return "SKIPPED"

    status = "UNKNOWN"
    detail = "Malware scanner unavailable; evidence remains blocked."
    scan_result = None
    storage_client = None
    promoted_key = None
    try:
        storage_metadata_mismatch = False
        if str(evidence["object_key"]).startswith("database://"):
            # The database fallback is the supported storage path when optional
            # Supabase Storage S3 credentials are not configured. Read bytes
            # through the same claim-fenced DB path as the interactive rescan.
            with rescueiq.connect() as db:
                content_row = db.execute(
                    "SELECT content_bytes FROM organization_evidence WHERE id=?",
                    (evidence_id,),
                ).fetchone()
            stored_bytes = content_row["content_bytes"] if content_row else None
            raw = bytes(stored_bytes or b"")
            storage_metadata_mismatch = stored_bytes is None
        else:
            _provider, bucket, storage_client = network._evidence_store()
            stored = storage_client.get_object(Bucket=bucket, Key=evidence["object_key"])
            body = stored["Body"]
            metadata = stored.get("Metadata") or {}
            try:
                raw = body.read(network.MAX_EVIDENCE_BYTES + 1)
            finally:
                body.close()
            storage_metadata_mismatch = (
                stored.get("ContentLength") != evidence["size_bytes"]
                or metadata.get("sha256") != evidence["sha256"]
            )

        digest = hashlib.sha256(raw).hexdigest()
        if (storage_metadata_mismatch
                or len(raw) != evidence["size_bytes"]
                or len(raw) > network.MAX_EVIDENCE_BYTES
                or digest != evidence["sha256"]):
            status = "QUARANTINED"
            detail = "Stored evidence integrity check failed."
        else:
            scan_result = network._scan_evidence(
                io.BytesIO(raw), expected_sha256=evidence["sha256"]
            )
            status = "CLEAN" if network._scan_verdict(scan_result) == "CLEAN" else "QUARANTINED"
            detail = "Evidence passed malware rescan." if status == "CLEAN" else "Malware detected."
            pending_prefix = f"private/organization-evidence-pending/{evidence['organization_id']}/"
            if status == "CLEAN" and evidence["object_key"].startswith(pending_prefix):
                extension = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}.get(
                    evidence["content_type"]
                )
                if not extension:
                    status = "QUARANTINED"
                    detail = "Evidence content type is not eligible for promotion."
                else:
                    candidate_key = (
                        f"private/organization-evidence/{evidence['organization_id']}/"
                        f"{uuid.uuid4().hex}.{extension}"
                    )
                    promote_args = {
                        "Bucket": bucket,
                        "Key": candidate_key,
                        "Body": io.BytesIO(raw),
                        "ContentLength": len(raw),
                        "ContentType": evidence["content_type"],
                        "CacheControl": "private, no-store",
                        "Metadata": {"sha256": evidence["sha256"]},
                    }
                    try:
                        storage_client.put_object(**promote_args)
                        promoted_key = candidate_key
                    except Exception:
                        status = "UNKNOWN"
                        detail = "Clean evidence could not be moved out of private quarantine."
                        logger.exception("Could not promote clean evidence id=%s", evidence_id)
    except network.EvidenceMalwareScanUnavailable as exc:
        detail = str(exc)
    except network.EvidenceStorageUnavailable as exc:
        detail = str(exc)
    except Exception:
        logger.exception("Evidence rescan failed for evidence_id=%s", evidence_id)
        detail = "Evidence retrieval or scanning failed; evidence remains blocked."
    # network._evidence_store() returns a process-cached boto3 client.
    # Closing it here would invalidate the shared client for later records in
    # this same batch. The worker runs each batch in a short-lived subprocess,
    # so the process releases the client and its connection pool on exit.

    try:
        with rescueiq.connect() as db:
            updated = db.execute(
                """
                UPDATE organization_evidence
                SET object_key=?, scan_status=?, scanned_at=?,
                    scan_provider=COALESCE(?, scan_provider),
                    scan_signature_version=COALESCE(?, scan_signature_version),
                    scan_signature_updated_at=COALESCE(?, scan_signature_updated_at),
                    scan_token=NULL, scan_claimed_at=NULL
                WHERE id=? AND scan_token=?
                """,
                (promoted_key or evidence["object_key"], status, rescueiq.utc_text(),
                 network._scan_metadata(scan_result).get("provider"),
                 network._scan_metadata(scan_result).get("signature_version"),
                 network._scan_metadata(scan_result).get("signature_updated_at"),
                 evidence_id, scan_token),
            )
            if updated.rowcount != 1:
                logger.warning("Evidence rescan claim changed before completion: id=%s", evidence_id)
                if promoted_key and storage_client:
                    try:
                        storage_client.delete_object(Bucket=bucket, Key=promoted_key)
                    except Exception:
                        logger.exception("Could not remove an uncommitted promoted evidence object")
                return "CONFLICT"
            if status == "QUARANTINED" and evidence["status"] == "APPROVED":
                suspended = db.execute("""
                    UPDATE organizations SET status='SUSPENDED', reviewed_by=NULL,
                        reviewed_at=?, review_note=?
                    WHERE id=? AND status='ACTIVE'
                """, (rescueiq.utc_text(),
                      "An approved verification document failed malware or integrity rescan.",
                      evidence["organization_id"]))
                if suspended.rowcount == 1:
                    organization_id = evidence["organization_id"]
                    db.execute("""
                        UPDATE organization_members
                        SET status='SUSPENDED', organization_suspension_restore=1
                        WHERE organization_id=? AND status='ACTIVE'
                    """, (organization_id,))
                    db.execute("""
                        UPDATE organization_invitations SET revoked_at=?
                        WHERE organization_id=? AND accepted_at IS NULL AND revoked_at IS NULL
                    """, (rescueiq.utc_text(), organization_id))
                    # Match the synchronous admin-rescan path: a quarantined
                    # approved document suspends the organization, cancels all
                    # live offers and takes previously BUSY units offline.
                    dispatches = db.execute("""
                        SELECT id, status, unit_id FROM dispatch_requests
                        WHERE organization_id=? AND status IN ('PENDING', 'ACCEPTED', 'CONFIRMED')
                        ORDER BY id
                    """, (organization_id,)).fetchall()
                    for dispatch in dispatches:
                        cancelled = db.execute("""
                            UPDATE dispatch_requests
                            SET status='CANCELLED',
                                confirmation_note=?
                            WHERE id=? AND status IN ('PENDING', 'ACCEPTED', 'CONFIRMED')
                        """, ("Organization suspended after an approved verification document failed malware or integrity rescan.",
                              dispatch["id"]))
                        if cancelled.rowcount == 1:
                            if dispatch["unit_id"] is not None:
                                db.execute("""
                                    UPDATE organization_units SET availability='OFFLINE'
                                    WHERE id=? AND organization_id=? AND availability='BUSY'
                                """, (dispatch["unit_id"], organization_id))
                            with rescueiq.app.test_request_context():
                                rescueiq.record_audit_event(
                                    db, "dispatch.offer_cancelled", "dispatch_request", dispatch["id"],
                                    {"organization_id": organization_id,
                                     "reason": "organization_suspended",
                                     "previous_status": dispatch["status"],
                                     "source": "scheduled_worker"},
                                )
                    with rescueiq.app.test_request_context():
                        rescueiq.record_audit_event(
                            db, "organization.suspended_evidence_quarantine",
                            "organization", organization_id,
                            {"evidence_id": evidence_id, "scan_status": status,
                             "source": "scheduled_worker"},
                        )
            with rescueiq.app.test_request_context():
                rescueiq.record_audit_event(
                    db,
                    "organization.evidence_rescanned",
                    "organization_evidence",
                    evidence_id,
                    {"organization_id": evidence["organization_id"],
                     "scan_status": status, "source": "scheduled_worker"},
                )
    except Exception:
        # A failed persistence transaction must never leave a stale CLEAN
        # verdict. Best-effort release the fenced claim as UNKNOWN so the
        # next worker cycle can retry immediately instead of waiting 15 min.
        logger.exception("Could not persist evidence rescan result: id=%s", evidence_id)
        try:
            with rescueiq.connect() as db:
                db.execute(
                    """
                    UPDATE organization_evidence
                    SET scan_status='UNKNOWN', scanned_at=NULL,
                        scan_token=NULL, scan_claimed_at=NULL
                    WHERE id=? AND scan_token=?
                    """,
                    (evidence_id, scan_token),
                )
        except Exception:
            logger.exception("Could not release failed evidence rescan claim: id=%s", evidence_id)
        if promoted_key and storage_client:
            try:
                storage_client.delete_object(Bucket=bucket, Key=promoted_key)
            except Exception:
                logger.exception("Could not remove an uncommitted promoted evidence object")
        return "UNKNOWN"
    if status == "CLEAN" and promoted_key and storage_client:
        try:
            storage_client.delete_object(Bucket=bucket, Key=evidence["object_key"])
        except Exception:
            # The database now points to the verified clean object. A leftover
            # pending-prefix copy remains private and is safe to remove later.
            logger.exception("Could not remove the scanned quarantine object id=%s", evidence_id)
    logger.info("Evidence rescan id=%s status=%s detail=%s", evidence_id, status, detail)
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=50, help="Maximum records per run (1–500).")
    parser.add_argument("--stale-days", type=int, default=30,
                        help="Recheck CLEAN records older than this many days; 0 disables stale scans.")
    args = parser.parse_args()
    if not 1 <= args.limit <= 500 or not 0 <= args.stale_days <= 3650:
        parser.error("--limit must be 1–500 and --stale-days must be 0–3650")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cutoff = None
    if args.stale_days:
        cutoff = rescueiq.utc_text(datetime.now(timezone.utc) - timedelta(days=args.stale_days))

    with rescueiq.connect() as db:
        if cutoff:
            rows = db.execute(
                """
                SELECT id FROM organization_evidence
                WHERE (scan_token IS NULL OR scan_claimed_at IS NULL OR scan_claimed_at<?)
                  AND (scan_status='UNKNOWN' OR
                       (scan_status='CLEAN' AND (scanned_at IS NULL OR scanned_at<?)))
                ORDER BY created_at ASC, id ASC LIMIT ?
                """,
                (rescueiq.utc_text(datetime.now(timezone.utc) - timedelta(minutes=15)),
                 cutoff, args.limit),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT id FROM organization_evidence
                WHERE (scan_token IS NULL OR scan_claimed_at IS NULL OR scan_claimed_at<?)
                  AND scan_status='UNKNOWN'
                ORDER BY created_at ASC, id ASC LIMIT ?
                """,
                (rescueiq.utc_text(datetime.now(timezone.utc) - timedelta(minutes=15)),
                 args.limit),
            ).fetchall()

    totals = {"CLEAN": 0, "QUARANTINED": 0, "UNKNOWN": 0, "SKIPPED": 0, "CONFLICT": 0}
    for row in rows:
        result = rescan_one(int(row["id"]))
        totals[result] = totals.get(result, 0) + 1
    logger.info("Evidence rescan batch complete: selected=%s totals=%s", len(rows), totals)
    # A scanner/storage outage is visible to the scheduler as a failed run.
    return 1 if totals["UNKNOWN"] or totals["CONFLICT"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
