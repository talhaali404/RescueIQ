"""Scheduled malware rescan worker for organization evidence.

Run as a dedicated cron/worker process, never inside a web request:
    python scripts/rescan_organization_evidence.py --limit 50 --stale-days 30

The worker only rechecks UNKNOWN evidence and CLEAN evidence whose scan is old.
QUARANTINED files remain blocked and require an explicit administrator rescan.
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
            SELECT id, organization_id, object_key, size_bytes, sha256, status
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
    storage_client = None
    try:
        _, bucket, storage_client = network._evidence_store()
        stored = storage_client.get_object(Bucket=bucket, Key=evidence["object_key"])
        body = stored["Body"]
        metadata = stored.get("Metadata") or {}
        try:
            raw = body.read(network.MAX_EVIDENCE_BYTES + 1)
        finally:
            body.close()

        digest = hashlib.sha256(raw).hexdigest()
        if (stored.get("ContentLength") != evidence["size_bytes"]
                or metadata.get("sha256") != evidence["sha256"]
                or len(raw) != evidence["size_bytes"]
                or len(raw) > network.MAX_EVIDENCE_BYTES
                or digest != evidence["sha256"]):
            status = "QUARANTINED"
            detail = "Stored evidence integrity check failed."
        else:
            result = network._scan_evidence(io.BytesIO(raw))
            status = "CLEAN" if result == "CLEAN" else "QUARANTINED"
            detail = "Evidence passed malware rescan." if status == "CLEAN" else "Malware detected."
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

    with rescueiq.connect() as db:
        updated = db.execute(
            """
            UPDATE organization_evidence
            SET scan_status=?, scanned_at=?, scan_token=NULL, scan_claimed_at=NULL
            WHERE id=? AND scan_token=?
            """,
            (status, rescueiq.utc_text(), evidence_id, scan_token),
        )
        if updated.rowcount != 1:
            logger.warning("Evidence rescan claim changed before completion: id=%s", evidence_id)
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
                db.execute("""
                    UPDATE organization_members SET status='SUSPENDED', organization_suspension_restore=1
                    WHERE organization_id=? AND status='ACTIVE'
                """, (evidence["organization_id"],))
                with rescueiq.app.test_request_context():
                    rescueiq.record_audit_event(
                        db, "organization.suspended_evidence_quarantine",
                        "organization", evidence["organization_id"],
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
