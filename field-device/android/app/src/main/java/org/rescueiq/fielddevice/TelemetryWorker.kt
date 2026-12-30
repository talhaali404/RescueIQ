package org.rescueiq.fielddevice

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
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

    companion object { private const val MAX_RESPONSE_BYTES = 256 * 1024 }
}
