# RescueIQ Field Device (Android)

Initial native Android client for enrolled response-unit devices.

## Current implementation
- Android Keystore-backed AES-GCM encryption for the bearer token, sequence watermark and queued GPS points.
- Encrypted local queue with bounded capacity of 500 points.
- Operator-triggered GPS capture and explicit sync; no background location collection.
- WorkManager sync with exponential retry, heartbeat reconciliation and batches capped at 100.
- HTTPS-only API base URL; Android cloud backup disabled.

## Setup
Open `field-device/android` in Android Studio, install Android SDK 35 and run on Android 8+ with Google Play Services. Enter the deployed RescueIQ HTTPS API base URL, device ID and one-time token returned by the organization's device enrollment endpoint. Save once; the token field clears after encrypted storage.

The authorized operator must enroll the device in the RescueIQ Network portal first. The client cannot enroll or authorize itself.

## Limitations
This is an initial operator-triggered client, not a production fleet release. It currently uses the platform's last known GPS fix; it does not implement continuous foreground tracking, QR enrollment, device attestation or a production support/update channel. Complete the acceptance tests in `docs/NETWORK_FIELD_DEVICE_CLIENT.md`, add device-level integration tests and review Keystore invalidation and encrypted-file recovery on target hardware before field deployment.
