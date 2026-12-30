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
import kotlin.math.min
import kotlin.random.Random

class TelemetryWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    private val client = OkHttpClient.Builder().callTimeout(20, TimeUnit.SECONDS).build()
    override suspend fun doWork(): Result {
        val store = SecureStore(applicationContext.filesDir.resolve("device-state.enc"))
        val state = try { store.read() } catch (_: Exception) { return Result.failure() }
        val token = state.optString("token")
        val deviceId = state.optString("device_id")
        val base = inputData.getString("api_base")?.trimEnd('/')
        if (token.isBlank() || deviceId.isBlank() || base.isNullOrBlank()) return Result.failure()
        try {
            val heartbeat = JSONObject().toString().toRequestBody("application/json".toMediaType())
            val check = Request.Builder().url("$base/api/network/devices/$deviceId/heartbeat")
                .header("Authorization", "Bearer $token").post(heartbeat).build()
            client.newCall(check).execute().use { response ->
                if (response.code == 401 || response.code == 403) return Result.failure()
                if (!response.isSuccessful) return retry()
                val body = JSONObject(response.body?.string().orEmpty())
                val watermark = body.optLong("last_sequence", 0)
                val queue = state.optJSONArray("queue") ?: JSONArray()
                if (watermark > state.optLong("sequence", 0)) return Result.failure()
                if (queue.length() == 0) return Result.success()
                val batch = JSONArray()
                for (i in 0 until min(queue.length(), min(100, body.optInt("max_batch_size", 100)))) batch.put(queue.getJSONObject(i))
                val payload = JSONObject().put("locations", batch).toString().toRequestBody("application/json".toMediaType())
                val upload = Request.Builder().url("$base/api/network/devices/$deviceId/locations/batch")
                    .header("Authorization", "Bearer $token").post(payload).build()
                client.newCall(upload).execute().use { sent ->
                    if (sent.code == 401 || sent.code == 403 || sent.code == 409) return Result.failure()
                    if (!sent.isSuccessful) return retry()
                    val ack = JSONObject(sent.body?.string().orEmpty())
                    val accepted = ack.optInt("accepted", 0)
                    if (accepted !in 0..batch.length()) return Result.failure()
                    val remaining = JSONArray()
                    for (i in accepted until queue.length()) remaining.put(queue.getJSONObject(i))
                    state.put("queue", remaining)
                    store.write(state)
                    return if (remaining.length() > 0) retry() else Result.success()
                }
            }
        } catch (_: Exception) { return retry() }
    }
    private fun retry(): Result {
        val delay = min(6 * 60 * 60L, 30L * (1L shl min(runAttemptCount, 10))) + Random.nextLong(0, 20)
        return Result.retry().also { /* WorkManager applies configured backoff; bounded jitter is used by scheduling policy. */ }
    }
}
