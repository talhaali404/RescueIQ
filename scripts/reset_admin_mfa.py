"""Offline, explicitly authorized administrator MFA recovery utility."""
import argparse
import os
import sys

import app as rescueiq


def reset_admin_mfa(email):
    normalized = email.strip().lower()
    with rescueiq.connect() as db:
        user = db.execute(
            "SELECT id FROM users WHERE email=? AND role='admin'", (normalized,)
        ).fetchone()
        if user is None:
            return False
        db.execute("""
            UPDATE users SET totp_secret=NULL, totp_pending_secret=NULL,
                totp_enabled=0, totp_last_counter=NULL, recovery_codes=NULL
            WHERE id=? AND role='admin'
        """, (user["id"],))
        db.execute("""
            INSERT INTO audit_events(actor_user_id, action, entity_type, entity_id, details_json, created_at)
            VALUES (NULL, 'security.mfa_operator_reset', 'user', ?, ?, ?)
        """, (user["id"], '{"method":"offline_operator_tool"}', rescueiq.utc_text()))
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reset an administrator's MFA enrollment after verified offline identity checks.")
    parser.add_argument("--email", required=True, help="Administrator email address")
    parser.add_argument("--confirm-email", required=True, help="Repeat the exact administrator email")
    args = parser.parse_args(argv)

    if not rescueiq.IS_PRODUCTION:
        parser.error("This recovery utility is restricted to production mode.")
    if os.environ.get("RESCUEIQ_ALLOW_MFA_RESET") != "1":
        parser.error("Set RESCUEIQ_ALLOW_MFA_RESET=1 only during an approved recovery operation.")
    if args.email.strip().lower() != args.confirm_email.strip().lower():
        parser.error("--email and --confirm-email must match exactly.")
    if not reset_admin_mfa(args.email):
        print("No administrator with that email was found; no changes were made.", file=sys.stderr)
        return 1
    print("MFA reset recorded. The administrator must enroll a new authenticator at next sign-in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
