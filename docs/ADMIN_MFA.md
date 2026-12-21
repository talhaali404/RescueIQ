# Administrator multi-factor authentication

RescueIQ requires TOTP-based multi-factor authentication for administrator accounts whenever `RESCUEIQ_ENV=production`. The setting is also available for controlled testing with `RESCUEIQ_ADMIN_MFA_REQUIRED=1` in development.

## Enrollment

1. Sign in with the administrator email and password.
2. Production sign-in is held at the MFA enrollment page until setup is complete.
3. Add the displayed setup key to a TOTP authenticator (for example, an authenticator app or password manager).
4. Enter the current six-digit code to confirm enrollment.
5. Save the ten recovery codes in a password manager or offline secure location. They are displayed once only.

The setup URI is provided for authenticator apps that support manual URI entry. The setup key is sensitive and must not be shared.

## Subsequent sign-ins

After the password is accepted, administrators must enter a current TOTP code. A recovery code may be used instead; each recovery code is single-use. TOTP counters are persisted so an already accepted time-step cannot be replayed. The challenge endpoint is rate-limited and uses the shared production Redis limiter.

TOTP seeds are encrypted in the database using a key derived from the stable Flask `SECRET_KEY`. Recovery codes are stored as password hashes. Keep the production `SECRET_KEY` backed up in the organization's secret manager and restrict database access. Rotating `SECRET_KEY` without a planned MFA-secret re-encryption procedure will make existing TOTP seeds unreadable and invalidate sessions; do not rotate it casually.

## Scope and operational limitations

- MFA enforcement applies to administrator accounts; citizen accounts continue to use the existing password sign-in flow.
- Existing administrator accounts are required to enroll on their next production sign-in.
- There is no self-service MFA disable endpoint. If an administrator loses both the authenticator and all recovery codes, use the guarded offline recovery utility only after completing the organization's independent identity checks: set `RESCUEIQ_ALLOW_MFA_RESET=1`, then run `python scripts/reset_admin_mfa.py --email admin@example.org --confirm-email admin@example.org`. It requires production mode, matching email arguments and an explicit environment opt-in; it writes an audit event and forces fresh enrollment at the next sign-in. Never expose this operation as a public web route.
- These recovery codes are for the second factor only. They are **not** password-reset codes.
- Password reset is a separate email-based flow documented in `docs/ACCOUNT_RECOVERY.md`. It remains disabled until SMTP credentials, a verified sender and the public HTTPS base URL are configured. MFA recovery codes are not password-reset codes, and a password reset never disables or bypasses administrator MFA.
- This feature is application-level MFA, not an independent security certification. Test enrollment, sign-in, recovery-code storage, backup restoration and key custody in a non-production environment before go-live.
