# RescueIQ email password recovery

Password recovery uses a random, one-time URL token delivered through an explicitly configured SMTP account. It is separate from administrator MFA recovery codes.

## SMTP configuration

Set these values in the hosting platform's secret/configuration manager:

- `RESCUEIQ_SMTP_HOST`: SMTP server hostname.
- `RESCUEIQ_SMTP_PORT`: port; defaults to 587.
- `RESCUEIQ_SMTP_USERNAME` and `RESCUEIQ_SMTP_PASSWORD`: optional SMTP authentication pair.
- `RESCUEIQ_SMTP_FROM`: verified sender address permitted by the provider.
- `RESCUEIQ_SMTP_USE_SSL=1`: use implicit TLS (normally port 465). Otherwise the app requires STARTTLS (normally port 587).
- `RESCUEIQ_PUBLIC_BASE_URL`: canonical public origin, e.g. `https://rescueiq.example.org`. Production rejects a non-HTTPS URL.

Email delivery is enabled only when SMTP host, sender address, and public base URL are all configured. Without them, the forgot-password page continues to give a generic response but does not create tokens or claim that an email was sent. No provider is bundled; any SMTP provider can be used after its sender/domain and credentials are configured.

## Security behavior

- Reset tokens contain 256 bits of random entropy. Only a SHA-256 digest is stored in the database; the raw token exists only in the outgoing email and the user's URL.
- Links expire after 30 minutes. Requesting another link invalidates prior outstanding links for that account.
- A token is consumed with a conditional database update in the same transaction as the password update, preventing concurrent replay.
- Passwords must be 12–128 characters. Password hashes use Werkzeug's configured password hashing.
- A successful reset increments the account's session version, invalidating existing sessions on their next request, consumes other outstanding reset tokens, and writes an audit event.
- Unknown email addresses receive the same visible response as known addresses. Requests and token submissions are rate-limited.
- Reset forms use CSRF protection and no-store cache headers. Tokens are never written to application logs.
- SMTP delivery failure invalidates the newly created token; the page still returns the generic response.

## Operational notes

- Configure and test SMTP in a staging environment before production use. Confirm SPF, DKIM and DMARC alignment with the sender provider.
- Keep SMTP credentials in a secret manager. Do not commit them to `.env`, Git, CI artifacts or logs.
- Configure reverse-proxy access logs to redact or omit the `/reset-password/<token>` path. Treat reset URLs as credentials.
- Use HTTPS end-to-end and set `RESCUEIQ_PUBLIC_BASE_URL` to the canonical public origin. Never expose the app directly to untrusted networks.
- The feature does not verify account email addresses during registration; possession of the mailbox is demonstrated by completing the reset link, not by a separate email-verification badge.
- Email delivery is synchronous with the request and has a bounded SMTP timeout. For high-volume deployment, move delivery to a durable, monitored mail queue before scaling.
- Password recovery does not reset or disable administrator MFA. An administrator must still complete MFA after resetting their password.
