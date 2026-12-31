# RescueIQ Supabase Realtime authorization readiness

Date: 2026-12-31
Status: Not ready for private Realtime subscriptions; keep REST polling/SSE fallback.

## Observed authentication state

- The existing application authenticates through its own Flask session and the public.users table.
- Read-only counts show 3 RescueIQ custom users and 0 Supabase Auth users in the connected project.
- No Supabase Realtime tables are currently in the supabase_realtime publication.
- No Supabase Edge Functions are deployed.
- Existing public application tables use RLS with backend service_role policies; no organization-aware authenticated-user policies are configured for the Network tables.
- The Network migration intentionally grants access only to the backend service role and does not grant direct browser/mobile access.

## Why Realtime must remain disabled

A Supabase Realtime subscription is authorized using the client's access token and the table/channel RLS policy. The current Flask session cookie is not a Supabase Auth JWT. Publishing Network tables or granting authenticated access without a verified identity bridge would either expose data or result in unauthorized/no-event behavior.

Do not:
- expose the Supabase service-role key or Storage S3 secret to the browser/mobile client;
- create public Realtime channels for incident, dispatch, or organization data;
- grant broad SELECT to anon/authenticated to make subscriptions appear to work;
- sign custom user tokens with a shared legacy project JWT secret as a shortcut;
- publish sensitive tables before tenant-isolation tests pass.

## Safe migration options

### Preferred: staged Supabase Auth identity migration

1. Add a nullable unique supabase_user_id UUID reference to the existing public.users table.
2. Create/link Supabase Auth identities through a controlled invitation/password-reset flow. Existing Werkzeug password hashes must not be assumed import-compatible with Supabase Auth.
3. Require users to establish new Supabase Auth credentials or use an explicitly approved identity provider.
4. Keep the existing Flask session during a staged transition; link each authenticated Flask user to one verified Supabase Auth UUID.
5. Issue/refresh Supabase Auth access tokens for the client only after the identity link is verified.
6. Add a server-side helper mapping auth.uid() to the existing numeric RescueIQ user ID.
7. Add organization-aware RLS policies for each table and Storage object prefix, using membership status and role.
8. Test cross-organization access, revoked/suspended memberships, invitation transitions, and role changes with separate test identities.
9. Publish only the selected minimal event tables or private Broadcast topics after RLS acceptance.
10. Preserve REST polling/SSE as fallback during rollout and rollback.

This changes the login/session model and may require password resets for the existing accounts. No account was migrated and no auth settings were changed.

### Alternative: separately approved JWT issuer

A dedicated identity provider or custom JWT issuer can be evaluated if it is compatible with Supabase's current signing-key/JWKS model and supports stable UUID subjects and organization claims. It requires provider selection, signing-key custody, issuer/audience validation, token rotation, and a tested RLS mapping. Do not use the Supabase service-role key as a user token.

## Realtime rollout requirements

- Supabase Auth user identity must map to an existing RescueIQ user.
- JWT issuer, audience, expiry, signing key rotation, and role claims must be verified.
- Private channels only; organization membership must be checked on subscription and on every relevant authorization boundary.
- Use minimal event payloads (message IDs/incident IDs only); fetch message bodies and evidence through existing authorized REST endpoints.
- Do not send evidence bytes, personal medical details, or sensitive incident descriptions in broadcast payloads.
- Reconnect, duplicate delivery, missed events, and token refresh must fall back to database-authoritative REST reads.
- Realtime publication must include only selected tables and be accompanied by RLS grants/policies.
- Record successful positive and negative subscription tests before operational enablement.

## Current decision

Keep the current REST polling and SSE fallback. Supabase Realtime is not configured and must remain disabled until the authentication migration/JWT bridge and organization RLS policy set are approved and verified.
