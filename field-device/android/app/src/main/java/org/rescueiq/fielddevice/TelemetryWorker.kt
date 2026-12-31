package org.rescueiq.fielddevice

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import android.Manifest
import android.app.NotificationChannel
import android.app.PendingIntent
import android.content.Intent
import android.app.NotificationManager
import android.content.pm.PackageManager
import android.os.Build
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import java.net.URI
import java.io.ByteArrayOutputStream
import java.math.BigDecimal
import kotlin.math.min

class TelemetryWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    private val client = OkHttpClient.Builder()
        .callTimeout(20, TimeUnit.SECONDS)
        // Device bearer credentials must never follow an API redirect to another origin.
        .followRedirects(false)
        .followSslRedirects(false)
        .build()
    override suspend fun doWork(): Result {
        val store = SecureStore(applicationContext.filesDir.resolve("device-state.enc"))
        val state = try { store.read() } catch (_: Exception) { return Result.failure() }
        val token = state.optString("token")
        val deviceId = state.optString("device_id")
        val base = inputData.getString("api_base")?.trimEnd('/')
        val parsedDeviceId = deviceId.toLongOrNull()
        if (token.isBlank() || parsedDeviceId == null || parsedDeviceId <= 0 || base.isNullOrBlank()) return Result.failure()
        // WorkManager input can outlive an enrollment/configuration change. Never send
        // the current bearer token to a URL that is not the exact encrypted saved base.
        if (base != state.optString("api_base").trimEnd('/')) {
            return blocked(store, state, "Queued sync configuration no longer matches the encrypted device API address. Open the app and schedule a fresh sync.")
        }
        val parsedBase = runCatching { URI(base) }.getOrNull()
        if (parsedBase?.scheme != "https" || parsedBase.host.isNullOrBlank() ||
            parsedBase.userInfo != null || parsedBase.query != null || parsedBase.fragment != null) {
            return blocked(store, state, "Configured API URL is invalid or unsafe. Update it to a trusted HTTPS address.")
        }
        try {
            val heartbeat = JSONObject().toString().toRequestBody("application/json".toMediaType())
            val check = Request.Builder().url("$base/api/network/devices/$deviceId/heartbeat")
                .header("Authorization", "Bearer $token").post(heartbeat).build()
            client.newCall(check).execute().use { response ->
                if (response.code == 401 || response.code == 403) {
                    stopLocationSharing()
                    return blocked(store, state, "Device credential or organization access is no longer valid. GPS sharing was stopped; ask an authorized operator to reconcile access.")
                }
                if (!response.isSuccessful) return retry()
                val body = JSONObject(readBoundedBody(response))
                val watermark = exactLong(body.opt("last_sequence")) ?: -1L
                val maxBatchSize = exactLong(body.opt("max_batch_size")) ?: -1L
                val heartbeatDeviceId = exactLong(body.opt("device_id")) ?: -1L
                val heartbeatUnitId = exactLong(body.opt("unit_id")) ?: -1L
                val availability = body.optString("unit_availability")
                val syncEndpoint = body.optString("sync_endpoint")
                if (heartbeatDeviceId != parsedDeviceId || heartbeatUnitId <= 0 ||
                    watermark < 0 || maxBatchSize !in 1L..100L ||
                    availability !in setOf("AVAILABLE", "BUSY", "OFFLINE", "MAINTENANCE") ||
                    syncEndpoint != "/api/network/devices/$deviceId/locations/batch") {
                    return blocked(store, state, "Server heartbeat returned an invalid device identity, unit state, telemetry watermark, batch limit or sync endpoint.")
                }
                // Dispatch alerts are read-only notifications for a dispatch already
                // confirmed by a human administrator; the device cannot accept offers.
                pollConfirmedDispatches(store, state, token, deviceId, base)
                val queue = state.optJSONArray("queue") ?: JSONArray()
                if (watermark > state.optLong("sequence", 0)) return blocked(store, state, "Server sequence is ahead of this device. Stop sync and reconcile with an authorized operator.")
                if (queue.length() == 0) return Result.success()
                val batch = JSONArray()
                for (i in 0 until min(queue.length(), maxBatchSize.toInt())) batch.put(queue.getJSONObject(i))
                val payload = JSONObject().put("locations", batch).toString().toRequestBody("application/json".toMediaType())
                val upload = Request.Builder().url("$base/api/network/devices/$deviceId/locations/batch")
                    .header("Authorization", "Bearer $token").post(payload).build()
                client.newCall(upload).execute().use { sent ->
                    if (sent.code == 401 || sent.code == 403 || sent.code == 409) {
                        if (sent.code == 401 || sent.code == 403) stopLocationSharing()
                        return blocked(
                            store, state,
                            if (sent.code == 409) "Telemetry sequence conflict. Queue is preserved; operator reconciliation is required."
                            else "Device credential or organization access is no longer valid. GPS sharing was stopped; ask an authorized operator to reconcile access."
                        )
                    }
                    if (!sent.isSuccessful) return retry()
                    val ack = JSONObject(readBoundedBody(sent))
                    val results = ack.optJSONArray("results") ?: return Result.failure()
                    val acknowledged = results.length()
                    val ackWatermark = exactLong(ack.opt("last_sequence")) ?: -1L
                    val storedCount = exactLong(ack.opt("stored_count")) ?: -1L
                    val duplicateCount = exactLong(ack.opt("duplicate_count")) ?: -1L
                    val expectedLastSequence = exactLong(batch.getJSONObject(batch.length() - 1).opt("sequence")) ?: -1L
                    if (exactLong(ack.opt("device_id")) != parsedDeviceId ||
                        exactLong(ack.opt("unit_id")) != heartbeatUnitId ||
                        acknowledged != batch.length() ||
                        ackWatermark < watermark ||
                        ackWatermark < expectedLastSequence ||
                        ackWatermark > state.optLong("sequence", 0) ||
                        storedCount < 0 || duplicateCount < 0 ||
                        storedCount > acknowledged.toLong() ||
                        duplicateCount > acknowledged.toLong() ||
                        storedCount != acknowledged.toLong() - duplicateCount) return Result.failure()
                    // Never discard local points unless the server echoes each exact sequence in order.
                    var verifiedStoredCount = 0
                    var verifiedDuplicateCount = 0
                    for (index in 0 until acknowledged) {
                        val result = results.optJSONObject(index) ?: return Result.failure()
                        val receiptSequence = exactLong(result.opt("sequence"))
                        val sentSequence = exactLong(batch.getJSONObject(index).opt("sequence"))
                        if (receiptSequence == null || receiptSequence != sentSequence ||
                            !result.has("duplicate") ||
                            result.opt("duplicate") !is Boolean ||
                            !result.has("updated_current_location") ||
                            result.opt("updated_current_location") !is Boolean) return Result.failure()
                        if (result.getBoolean("duplicate")) verifiedDuplicateCount++
                        else verifiedStoredCount++
                    }
                    if (verifiedStoredCount.toLong() != storedCount || verifiedDuplicateCount.toLong() != duplicateCount) {
                        return Result.failure()
                    }
                    // The foreground GPS service may append points while this request is in flight.
                    // Re-read the latest encrypted state and remove only the exact acknowledged sequences.
                    val acknowledgedSequences = (0 until acknowledged).map {
                        batch.getJSONObject(it).optLong("sequence")
                    }.toSet()
                    val updatedState = store.updateIf(
                        { latest -> latest.optString("token") == token && latest.optString("device_id") == deviceId },
                        { latest ->
                            val latestQueue = latest.optJSONArray("queue") ?: JSONArray()
                            val remaining = JSONArray()
                            for (i in 0 until latestQueue.length()) {
                                val point = latestQueue.getJSONObject(i)
                                if (point.optLong("sequence") !in acknowledgedSequences) remaining.put(point)
                            }
                            latest.put("queue", remaining).put("sync_error", "").put("last_sync_at", java.time.Instant.now().toString())
                            latest
                        }
                    ) ?: return Result.success()
                    val remainingCount = updatedState.optJSONArray("queue")?.length() ?: 0
                    return if (remainingCount > 0) retry() else Result.success()
                }
            }
        } catch (_: Exception) { return retry() }
    }
    private fun pollConfirmedDispatches(store: SecureStore, initialState: JSONObject, token: String, deviceId: String, base: String) {
        val canNotify = (Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(applicationContext, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
            NotificationManagerCompat.from(applicationContext).areNotificationsEnabled()
        try {
            val cursor = initialState.optLong("last_dispatch_id", 0L)
            val offerCursor = initialState.optLong("last_offer_id", 0L)
            if (cursor < 0 || offerCursor < 0) return
            val request = Request.Builder()
                .url("$base/api/network/devices/$deviceId/dispatches?after_id=$cursor&after_offer_id=$offerCursor")
                .header("Authorization", "Bearer $token")
                .header("Accept", "application/json")
                .get().build()
            client.newCall(request).execute().use { response ->
                if (response.code == 401 || response.code == 403 || !response.isSuccessful) return
                val body = JSONObject(readBoundedBody(response))
                if (exactLong(body.opt("device_id")) != deviceId.toLongOrNull() ||
                    exactLong(body.opt("unit_id")) == null ||
                    body.opt("dispatch_acceptance_required") != "human_dispatcher_confirmation_already_recorded" ||
                    body.opt("offer_decision_required") != "authorized_human_organization_membership") return
                val items = body.optJSONArray("dispatches") ?: return
                val offers = body.optJSONArray("pending_offers") ?: return
                val offerStatuses = body.optJSONArray("offer_statuses") ?: return
                if (items.length() > 20 || offers.length() > 20 || offerStatuses.length() > 100) return
                var latestId = cursor
                var latestOfferId = offerCursor
                val notifications = NotificationManagerCompat.from(applicationContext)
                val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    manager.createNotificationChannel(
                        NotificationChannel(DISPATCH_CHANNEL, "RescueIQ dispatch alerts", NotificationManager.IMPORTANCE_HIGH)
                    )
                }
                for (index in 0 until items.length()) {
                    val item = items.optJSONObject(index) ?: return
                    val dispatchId = exactLong(item.opt("dispatch_id")) ?: return
                    val incidentId = exactLong(item.opt("incident_id")) ?: return
                    if (dispatchId <= latestId || incidentId <= 0) return
                    val title = item.optString("title").take(160)
                    val location = item.optString("location").take(180)
                    val category = item.optString("category").take(80)
                    val severity = item.optString("severity").take(40)
                    if (title.isBlank() || location.isBlank()) return
                    val inboxIntent = Intent(applicationContext, MainActivity::class.java)
                        .putExtra(MainActivity.EXTRA_OPEN_DISPATCH_INBOX, true)
                    val inboxPendingIntent = PendingIntent.getActivity(
                        applicationContext,
                        (dispatchId % Int.MAX_VALUE).toInt(),
                        inboxIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                    )
                    val notification = NotificationCompat.Builder(applicationContext, DISPATCH_CHANNEL)
                        .setContentIntent(inboxPendingIntent)
                        .setSmallIcon(android.R.drawable.ic_dialog_alert)
                        .setContentTitle("Confirmed RescueIQ dispatch · #$incidentId")
                        .setContentText("$severity $category · $location")
                        .setStyle(NotificationCompat.BigTextStyle().bigText("$title\n$severity $category\n$location\nThis assignment was confirmed by an authorized human dispatcher."))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                        .build()
                    if (canNotify) {
                        notifications.notify((dispatchId % Int.MAX_VALUE).toInt(), notification)
                    }
                    latestId = dispatchId
                }
                for (index in 0 until offers.length()) {
                    val offer = offers.optJSONObject(index) ?: return
                    val offerId = exactLong(offer.opt("offer_id")) ?: return
                    val incidentId = exactLong(offer.opt("incident_id")) ?: return
                    if (offerId <= latestOfferId || incidentId <= 0) return
                    val title = offer.optString("title").take(160)
                    val location = offer.optString("location").take(180)
                    if (title.isBlank() || location.isBlank()) return
                    val offerIntent = Intent(applicationContext, MainActivity::class.java)
                        .putExtra(MainActivity.EXTRA_OPEN_DISPATCH_INBOX, true)
                    val offerPendingIntent = PendingIntent.getActivity(
                        applicationContext,
                        ((offerId + 1) % Int.MAX_VALUE).toInt(),
                        offerIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                    )
                    val notification = NotificationCompat.Builder(applicationContext, DISPATCH_CHANNEL)
                        .setContentIntent(offerPendingIntent)
                        .setSmallIcon(android.R.drawable.ic_dialog_info)
                        .setContentTitle("Incoming RescueIQ offer · #$incidentId")
                        .setContentText("Organization dispatcher response required · $location")
                        .setStyle(NotificationCompat.BigTextStyle().bigText(
                            "$title\n${offer.optString("severity")} ${offer.optString("category")}\n$location\nReview and accept/reject through an authorized organization dispatcher in the Network portal."
                        ))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                        .build()
                    if (canNotify) notifications.notify(((offerId + 1) % Int.MAX_VALUE).toInt(), notification)
                    latestOfferId = offerId
                }
                if (latestId > cursor || latestOfferId > offerCursor || offerStatuses.length() > 0) {
                    store.updateIf(
                        { latest -> latest.optString("token") == token && latest.optString("device_id") == deviceId },
                        { latest ->
                            val inbox = latest.optJSONArray("dispatch_inbox") ?: JSONArray()
                            val knownIds = mutableSetOf<Long>()
                            for (savedIndex in 0 until inbox.length()) {
                                inbox.optJSONObject(savedIndex)?.let { saved ->
                                    exactLong(saved.opt("dispatch_id"))?.let { knownIds.add(it) }
                                }
                            }
                            for (itemIndex in 0 until items.length()) {
                                val item = items.getJSONObject(itemIndex)
                                val id = exactLong(item.opt("dispatch_id")) ?: continue
                                val incidentId = exactLong(item.opt("incident_id")) ?: continue
                                if (!knownIds.add(id)) continue
                                val saved = JSONObject()
                                    .put("dispatch_id", id)
                                    .put("incident_id", incidentId)
                                    .put("title", item.optString("title").take(160))
                                    .put("description", item.optString("description").take(4000))
                                    .put("category", item.optString("category").take(80))
                                    .put("severity", item.optString("severity").take(40))
                                    .put("location", item.optString("location").take(180))
                                    .put("latitude", item.opt("latitude"))
                                    .put("longitude", item.opt("longitude"))
                                    .put("created_at", item.optString("created_at").take(40))
                                    .put("confirmed_at", item.optString("confirmed_at").take(40))
                                    .put("confirmation_note", item.optString("confirmation_note").take(500))
                                    .put("dispatch_message", item.optString("dispatch_message").take(500))
                                    .put("status", "CONFIRMED")
                                inbox.put(saved)
                                while (inbox.length() > 100) inbox.remove(0)
                            }
                            val offerInbox = latest.optJSONArray("offer_inbox") ?: JSONArray()
                            val knownOfferIds = mutableSetOf<Long>()
                            for (savedIndex in 0 until offerInbox.length()) {
                                offerInbox.optJSONObject(savedIndex)?.let { saved ->
                                    exactLong(saved.opt("offer_id"))?.let { knownOfferIds.add(it) }
                                }
                            }
                            for (offerIndex in 0 until offers.length()) {
                                val offer = offers.getJSONObject(offerIndex)
                                val id = exactLong(offer.opt("offer_id")) ?: continue
                                val incidentId = exactLong(offer.opt("incident_id")) ?: continue
                                if (!knownOfferIds.add(id)) continue
                                offerInbox.put(JSONObject()
                                    .put("offer_id", id)
                                    .put("incident_id", incidentId)
                                    .put("title", offer.optString("title").take(160))
                                    .put("description", offer.optString("description").take(4000))
                                    .put("category", offer.optString("category").take(80))
                                    .put("severity", offer.optString("severity").take(40))
                                    .put("location", offer.optString("location").take(180))
                                    .put("latitude", offer.opt("latitude"))
                                    .put("longitude", offer.opt("longitude"))
                                    .put("offered_at", offer.optString("offered_at").take(40))
                                    .put("dispatch_message", offer.optString("dispatch_message").take(500))
                                    .put("status", "PENDING"))
                                while (offerInbox.length() > 100) offerInbox.remove(0)
                            }
                            for (statusIndex in 0 until offerStatuses.length()) {
                                val status = offerStatuses.optJSONObject(statusIndex) ?: continue
                                val statusId = exactLong(status.opt("offer_id")) ?: continue
                                for (savedIndex in 0 until offerInbox.length()) {
                                    val saved = offerInbox.optJSONObject(savedIndex) ?: continue
                                    if (exactLong(saved.opt("offer_id")) != statusId) continue
                                    saved.put("status", status.optString("status").take(24))
                                        .put("responded_at", status.optString("responded_at").take(40))
                                        .put("response_note", status.optString("response_note").take(500))
                                        .put("confirmed_at", status.optString("confirmed_at").take(40))
                                        .put("unit_id", status.opt("unit_id"))
                                    break
                                }
                            }
                            latest.put("dispatch_inbox", inbox)
                                .put("offer_inbox", offerInbox)
                                .put("last_dispatch_id", latestId)
                                .put("last_offer_id", latestOfferId)
                            latest
                        }
                    )
                }
            }
        } catch (_: SecurityException) {
            // Notification permission can be revoked while the worker is active.
        } catch (_: Exception) {
            // Dispatch polling is supplemental; telemetry sync must remain available.
        }
    }

    /** Parse protocol integers without JSONObject's truncating numeric coercions. */
    private fun exactLong(value: Any?): Long? {
        if (value !is Number) return null
        return runCatching { BigDecimal(value.toString()).longValueExact() }.getOrNull()
    }

    private fun readBoundedBody(response: okhttp3.Response): String {
        val stream = response.body?.byteStream() ?: return ""
        val output = ByteArrayOutputStream()
        stream.use { input ->
            val buffer = ByteArray(8192)
            var total = 0
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                total += count
                require(total <= MAX_RESPONSE_BYTES) { "Server response exceeded the safe size limit." }
                output.write(buffer, 0, count)
            }
        }
        return output.toString(Charsets.UTF_8.name())
    }

    private fun blocked(store: SecureStore, state: JSONObject, message: String): Result {
        // Do not overwrite GPS points queued after the worker's initial read.
        runCatching {
            store.updateIf(
                { latest -> latest.optString("token") == state.optString("token") &&
                    latest.optString("device_id") == state.optString("device_id") &&
                    latest.optString("token").isNotBlank() },
                { latest ->
                    latest.put("sync_error", message).put("last_sync_at", java.time.Instant.now().toString())
                    latest
                }
            )
        }
        return Result.failure()
    }
    private fun stopLocationSharing() {
        // A revoked device or suspended organization must not keep collecting GPS
        // points locally after the server has explicitly denied its credentials.
        applicationContext.stopService(
            android.content.Intent(applicationContext, LocationTrackingService::class.java)
        )
    }

    private fun retry(): Result {
        return Result.retry()
    }

    companion object {
        private const val MAX_RESPONSE_BYTES = 256 * 1024
        private const val DISPATCH_CHANNEL = "rescueiq-confirmed-dispatches"
    }
}
