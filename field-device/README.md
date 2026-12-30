# RescueIQ Field Device (Android)

Initial native Android client for enrolled response-unit devices.

## Current implementation
- Android Keystore-backed AES-GCM encryption for the bearer token, sequence watermark and queued GPS points. Encrypted state reads and writes are size-bounded and fail closed on malformed or oversized files; interrupted temporary files are cleaned after atomic replacement attempts; sign-out also removes interrupted temporary state files.
- Encrypted local queue with bounded capacity of 500 points and explicit protection against invalid or exhausted 64-bit telemetry sequence numbers.
- Operator-triggered one-shot GPS capture and an explicit, visible foreground-service mode for continuous GPS sharing. Sign-out first invalidates credentials and clears the queue under the shared storage lock, then stops GPS production, cancels periodic and manual sync work, and removes encrypted state. Guarded atomic updates require the original active token and device ID, preventing an in-flight GPS callback or worker from recreating state or recording stale errors after logout. Location capture and continuous tracking both require active enrollment and cannot queue points after credentials are invalidated. The UI warns if local erasure fails. Continuous sharing displays an ongoing Android notification with its own Stop sharing action, and can also be stopped from the app; it is never started silently.
- GPS capture rejects invalid coordinates, fixes with accuracy worse than 500 metres and fixes older than two minutes or more than two minutes in the future. Continuous tracking applies the same quality checks and stops if encrypted local storage fails, rather than silently continuing without durable queue writes. GPS callbacks, one-shot capture and sync acknowledgements use atomic read-transform-write transactions on the process-wide encrypted-state store, preventing a sync response from overwriting points queued while a network request was in flight.
- WorkManager sync with exponential retry, heartbeat reconciliation and batches capped at 100. Server response bodies are size-bounded before JSON parsing. Acknowledgements must echo the exact ordered sequence list before any queue entry is removed; atomic queue transactions preserve points captured while an upload is in flight.
- HTTPS-only API base URL validated to reject embedded credentials, query strings and fragments before the device token is sent; authenticated OkHttp requests do not follow redirects, preventing bearer-token forwarding to a redirected host; changing the enrolled device is blocked while telemetry remains queued. Manual sync requests are uniquely queued to avoid duplicate workers. Android cloud backup disabled.

## Setup
Open `field-device/android` in Android Studio, install Android SDK 35 and run on Android 8+ with Google Play Services. Enter the deployed RescueIQ HTTPS API base URL, device ID and one-time token returned by the organization's device enrollment endpoint. Save once; the token field clears after encrypted storage.

The authorized operator must enroll the device in the RescueIQ Network portal first. The client cannot enroll or authorize itself.

## Limitations
This is an initial operator-triggered client, not a production fleet release. One-shot capture currently uses the platform's last known GPS fix. QR enrollment, device attestation and a production support/update channel are not implemented. Complete the acceptance tests in `docs/NETWORK_FIELD_DEVICE_CLIENT.md`, add device-level integration tests and review Keystore invalidation and encrypted-file recovery on target hardware before field deployment.
