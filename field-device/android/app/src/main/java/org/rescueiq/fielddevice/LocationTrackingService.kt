package org.rescueiq.fielddevice

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import org.json.JSONArray
import org.json.JSONObject

/** Explicitly user-started foreground location tracking; stop action immediately removes updates. */
class LocationTrackingService : Service() {
    private val client by lazy { LocationServices.getFusedLocationProviderClient(this) }
    private lateinit var store: SecureStore
    private var callback: LocationCallback? = null
    private var callbackEnrollment: Pair<String, String>? = null
    @Volatile private var trackingRequested = false

    override fun onCreate() {
        super.onCreate()
        store = SecureStore(filesDir.resolve("device-state.enc"))
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopTracking()
            return START_NOT_STICKY
        }
        // Android may recreate a START_STICKY service with a null intent after
        // process death. GPS sharing is privacy-sensitive and must be explicitly
        // started again by an operator rather than silently resumed.
        if (intent?.action != ACTION_START) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            stopSelf()
            return START_NOT_STICKY
        }
        // START_STICKY may restart a service after Android reclaims its process.
        // Never resume location sharing unless the encrypted enrollment is still active.
        val enrollment = runCatching {
            val state = store.read()
            val savedToken = state.optString("token")
            val savedDeviceId = state.optString("device_id")
            if (savedToken.isBlank() || savedDeviceId.toLongOrNull()?.let { it > 0 } != true) null
            else savedToken to savedDeviceId
        }.getOrNull()
        if (enrollment == null) {
            stopSelf()
            return START_NOT_STICKY
        }
        // A callback created for an earlier enrollment must never append GPS
        // points to a newly enrolled device after credential rotation or switch.
        startForeground(NOTIFICATION_ID, notification("Sharing GPS with your authorized RescueIQ organization"))
        if (callback != null && callbackEnrollment == enrollment) return START_STICKY
        // A new enrollment must not inherit a callback created for old credentials.
        callback?.let { client.removeLocationUpdates(it) }
        callback = null
        callbackEnrollment = null
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 30_000L)
            .setMinUpdateIntervalMillis(15_000L)
            .setMinUpdateDistanceMeters(25f)
            .build()
        trackingRequested = true
        val activeCallback = object : LocationCallback() {
            override fun onLocationResult(result: LocationResult) {
                result.locations.forEach { location ->
                    if (!location.latitude.isFinite() || !location.longitude.isFinite() ||
                        location.latitude !in -90.0..90.0 || location.longitude !in -180.0..180.0 ||
                        !location.hasAccuracy() || !location.accuracy.isFinite() || location.accuracy !in 0f..500f ||
                        location.time <= 0L || location.time > System.currentTimeMillis() + 120_000L || System.currentTimeMillis() - location.time > 120_000L) {
                        return@forEach
                    }
                    runCatching {
                        var queueFull = false
                        store.update { state ->
                            if (state.optString("token") != enrollment.first ||
                                state.optString("device_id") != enrollment.second) {
                                throw IllegalStateException("Device enrollment changed; GPS sharing stopped.")
                            }
                            val queue = state.optJSONArray("queue") ?: JSONArray()
                            if (queue.length() >= 500) {
                                queueFull = true
                                state.put("sync_error", "Offline location queue is full. Connect to the internet and sync before tracking resumes.")
                                state
                            } else {
                                val previousSequence = state.optLong("sequence", 0)
                                require(previousSequence in 0 until Long.MAX_VALUE) { "Telemetry sequence is exhausted or invalid." }
                                val sequence = previousSequence + 1
                                queue.put(JSONObject().put("sequence", sequence)
                                    .put("latitude", location.latitude).put("longitude", location.longitude)
                                    .put("accuracy", location.accuracy.toDouble())
                                    .put("recorded_at", java.time.Instant.ofEpochMilli(location.time).toString()))
                                state.put("sequence", sequence).put("queue", queue)
                            }
                        }
                        if (queueFull) stopTracking()
                    }.onFailure { error ->
                        // Sign-out invalidates credentials before stopping this service.
                        // Do not recreate encrypted state or write a stale error after logout.
                        runCatching {
                            store.updateIf(
                                { state -> state.optString("token") == enrollment.first &&
                                    state.optString("device_id") == enrollment.second },
                                { state ->
                                    state.put("sync_error", "GPS tracking stopped because encrypted local storage failed: " +
                                        (error.message ?: "storage error"))
                                    state
                                }
                            )
                        }
                        stopTracking()
                    }
                }
            }
        }
        callback = activeCallback
        callbackEnrollment = enrollment
        try {
            client.requestLocationUpdates(request, activeCallback, mainLooper)
                .addOnSuccessListener {
                    // Stop can race asynchronous registration. If the request was
                    // cancelled or replaced before Play Services completed, remove
                    // this exact callback so GPS cannot silently restart.
                    if (!trackingRequested || callback !== activeCallback || callbackEnrollment != enrollment) {
                        client.removeLocationUpdates(activeCallback)
                    }
                }
                .addOnFailureListener {
                    // Do not leave a foreground notification implying GPS is active
                    // when Google Play Services rejected the registration.
                    if (callback === activeCallback) stopTracking()
                }
        } catch (_: SecurityException) {
            stopTracking()
        }
        return START_STICKY
    }

    private fun stopTracking() {
        trackingRequested = false
        callback?.let { client.removeLocationUpdates(it) }
        callback = null
        callbackEnrollment = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "RescueIQ location sharing", NotificationManager.IMPORTANCE_LOW))
        }
    }

    private fun notification(message: String): Notification {
        val stopIntent = Intent(this, LocationTrackingService::class.java).setAction(ACTION_STOP)
        val stopPendingIntent = PendingIntent.getService(
            this, 7102, stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("RescueIQ Field Device")
            .setContentText(message)
            .setOngoing(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .addAction(android.R.drawable.ic_media_pause, "Stop sharing", stopPendingIntent)
            .build()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        callback?.let { client.removeLocationUpdates(it) }
        trackingRequested = false
        callback = null
        callbackEnrollment = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_START = "org.rescueiq.fielddevice.START_TRACKING"
        const val ACTION_STOP = "org.rescueiq.fielddevice.STOP_TRACKING"
        private const val CHANNEL_ID = "rescueiq-location"
        private const val NOTIFICATION_ID = 7101
    }
}
