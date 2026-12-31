# RescueIQ private evidence object storage

The application already supports AWS S3, Cloudflare R2 and Supabase Storage through their S3-compatible APIs. Uploads are malware-scanned before the object is written, object keys are generated server-side under an organization-scoped private prefix, metadata records the content digest, and downloads are streamed through Flask only after membership, evidence status, object metadata, byte length and SHA-256 checks. The browser is not given public object URLs or presigned download URLs.

## Provider choice

- AWS S3 is the recommended staging reference because the application explicitly requests SSE-S3 (AES256) on upload and AWS bucket/IAM policies can enforce TLS and encryption.
- Cloudflare R2 encrypts stored objects at rest by provider design. Keep the bucket private and issue a dedicated API token limited to the single bucket and required object operations.
- Supabase Storage S3-compatible access keys bypass Storage RLS. Use a dedicated S3 access key, a private bucket and a project policy that limits access to the application service identity. Do not use the service-role key in a browser.

## Required environment

- RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=s3, r2 or supabase
- RESCUEIQ_EVIDENCE_S3_BUCKET
- RESCUEIQ_EVIDENCE_S3_REGION (AWS region; auto for R2; project region for Supabase)
- RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL (required for R2 and Supabase; HTTPS only)
- RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID
- RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY

Keep these server-only in a managed secret store. Do not commit credentials or place them in frontend build variables.

## Bucket controls

For AWS S3:
1. Enable all four S3 Block Public Access settings at account and bucket scope.
2. Set Object Ownership to Bucket owner enforced (ACLs disabled).
3. Enable default encryption (SSE-S3 or SSE-KMS). The current application explicitly sends SSE-S3 for AWS uploads; if using a customer-managed KMS key, add a reviewed application setting and grant only the app role kms:Encrypt/kms:Decrypt before selecting it.
4. Apply the companion bucket policy template in aws-evidence-bucket-policy.json after replacing the bucket placeholder and reviewing the account's policy requirements.
5. Grant the application role only the object operations required by the deployed workflows, scoped to the evidence prefix. The companion aws-evidence-app-iam-policy.json is a starting object-only policy for GetObject, PutObject and rollback DeleteObject under private/organization-evidence/*. Avoid bucket administration and public ACL permissions.
6. For a separate-account/region recovery copy, enable versioning on both buckets and review aws-evidence-replication-config.json. Replace all placeholders, create the dedicated replication role/policies, and apply only after the destination owner approves. This configuration covers new object versions; existing evidence requires a separately planned S3 Batch Replication/copy with inventory and checksum reconciliation. Delete-marker replication is disabled so accidental source deletes do not silently erase recovery copies; destination retention/orphan reconciliation must be handled under the approved retention policy.
7. Enable CloudTrail data events or equivalent object access audit logging, and configure lifecycle/retention only after the evidence retention policy is approved.

For R2:
1. Keep public bucket access and public custom domains disabled.
2. Create a bucket-scoped API token with object read/write permissions only for this bucket.
3. Keep S3 API credentials server-side and use the HTTPS account endpoint.
4. Confirm the account's encryption and retention controls and enable available audit logs.

For Supabase:
1. Create a private Storage bucket; do not enable public access.
2. Generate dedicated S3 access keys in Storage S3 Configuration. These keys bypass RLS, so keep them only in the server secret store.
3. Restrict key access and project membership; use the HTTPS S3 endpoint and verify provider-side encryption/backup controls with the project owner.

## Provisioning and safe migration

No live data migration is included or authorized. For a new staging bucket, create an empty private bucket and configure credentials. For an existing deployment, preserve current objects and metadata. A future migration must use a separate inventory and copy phase, verify every copied object's length and SHA-256 against the application database, compare object counts, keep the old bucket read-only during cutover, retain a rollback window and never delete the source objects as part of the migration.

## Evidence security contract

- Do not enable public access, public website hosting, browser credentials or direct public object links.
- The application proxies authorized downloads; do not replace this with a long-lived signed URL. If signed URLs are introduced later, require a very short expiry, exact object scope and authorization at issuance.
- Scanner failure, stale signatures, upload timeout, object mismatch or failed scan persistence must leave evidence blocked/unknown or quarantined, never approved.
- Keep object metadata minimal; do not place names, email addresses, incident narratives or other personal data in object keys or metadata.
- Keep access logs private and retention-aligned. Do not log presigned URLs, tokens or evidence bytes.

## Resource and recovery notes

Object storage has no fixed local disk requirement. Budget for the expected evidence volume, provider request charges, versioning/retention overhead, lifecycle retention and off-site backup/replication. Enable provider-side versioning/retention only after legal retention requirements are defined. For AWS, use the cross-account replication template for new objects; for R2/Supabase, confirm provider-supported backup/replication capabilities and do not assume S3 replication semantics. Test restore/copy using synthetic staging evidence and compare the restored object's length/SHA-256 with its application metadata; do not restore or migrate production evidence without explicit authorization.

## Staging acceptance

Record the bucket name/region/provider (never credentials), public-access-block state, encryption mode, IAM/token scope, TLS-only policy, audit log status, upload/download authorization evidence, cross-organization denial, integrity mismatch quarantine and a synthetic restore/copy result. Until that evidence exists, storage is prepared but not operationally verified.
