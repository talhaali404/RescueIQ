package org.rescueiq.fielddevice

import android.Manifest
import androidx.appcompat.app.AlertDialog
import android.content.pm.PackageManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf
import com.google.android.gms.location.LocationServices
import com.google.mlkit.vision.barcode.GmsBarcodeScanning
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import java.net.URI
import java.io.IOException
import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody

class MainActivity : AppCompatActivity() {
    companion object {
        const val EXTRA_OPEN_DISPATCH_INBOX = "org.rescueiq.fielddevice.OPEN_DISPATCH_INBOX"
    }
    private lateinit var store: SecureStore
    private lateinit var api: EditText
    private lateinit var device: EditText
    private lateinit var token: EditText
    private lateinit var setupBundle: EditText
    private lateinit var humanEmail: EditText
    private lateinit var humanPassword: EditText
    private lateinit var humanMfaCode: EditText
    private lateinit var status: TextView
    private val httpClient by lazy {
        OkHttpClient.Builder().followRedirects(false).followSslRedirects(false).build()
    }
    private val locationClient by lazy { LocationServices.getFusedLocationProviderClient(this) }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = SecureStore(filesDir.resolve("device-state.enc"))
        val state = runCatching { store.read() }.getOrElse { JSONObject() }
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(32, 36, 32, 24) }
        fun field(label: String, value: String, secret: Boolean = false): EditText {
            root.addView(TextView(this).apply { text = label })
            return EditText(this).apply { setText(value); hint = label; isSingleLine = true; if (secret) inputType = 129; root.addView(this) }
        }
        root.addView(TextView(this).apply { text = "RESCUEIQ · FIELD DEVICE"; textSize = 22f })
        api = field("HTTPS API base URL", state.optString("api_base"))
        device = field("Enrolled device ID", state.optString("device_id"))
        token = field("One-time device token (shown only during entry)", "", true)
        setupBundle = field("Paste Android setup details copied from Network portal", "")
        root.addView(Button(this).apply { text = "Import setup details"; setOnClickListener { importSetupBundle() } })
        root.addView(Button(this).apply { text = "Scan enrollment QR code"; setOnClickListener { scanSetupQr() } })
        root.addView(TextView(this).apply { text = "HUMAN DISPATCHER SIGN-IN"; textSize = 18f })
        humanEmail = field("Organization member email", "")
        humanPassword = field("Account password", "", true)
        humanMfaCode = field("Authenticator code or one-time recovery code", "", true)
        status = TextView(this).apply { text = state.optString("sync_error").ifBlank { "Device credentials and human sessions are stored encrypted." }; root.addView(this) }
        root.addView(Button(this).apply { text = "Sign in as organization dispatcher"; setOnClickListener { signInHuman() } })
        root.addView(Button(this).apply { text = "Verify MFA challenge"; setOnClickListener { verifyHumanMfa() } })
        root.addView(Button(this).apply { text = "Review & respond to organization offers"; setOnClickListener { openHumanOffers() } })
        root.addView(Button(this).apply { text = "Retry pending human decisions"; setOnClickListener { retryPendingHumanDecisions() } })
        root.addView(Button(this).apply { text = "Manage response-unit availability"; setOnClickListener { openUnitAvailability() } })
        root.addView(Button(this).apply { text = "Sign out human session"; setOnClickListener { signOutHuman() } })
        root.addView(Button(this).apply { text = "Save secure device credentials"; setOnClickListener { saveCredentials() } })
        root.addView(Button(this).apply { text = "Start continuous GPS sharing"; setOnClickListener { startTracking() } })
        root.addView(Button(this).apply { text = "Stop GPS sharing"; setOnClickListener { stopTracking() } })
        root.addView(Button(this).apply { text = "Capture one location & queue"; setOnClickListener { capture() } })
        root.addView(Button(this).apply { text = "Sync queued locations"; setOnClickListener { scheduleSync() } })
        root.addView(Button(this).apply { text = "Open confirmed dispatch inbox"; setOnClickListener { showDispatchInbox() } })
        root.addView(Button(this).apply { text = "Sign out & erase credentials"; setOnClickListener {
            // First invalidate credentials under the shared store lock. Any in-flight
            // GPS callback or worker then observes the signed-out state before file removal.
            val invalidated = runCatching {
                store.update { state ->
                    state.put("token", "").put("device_id", "").put("queue", JSONArray())
                        .put("sync_error", "Signed out; local telemetry was intentionally erased.")
                        .put("human_session_cookie", "").put("human_mfa_pending_cookie", "").put("human_csrf_token", "")
                        .put("human_user_id", "").put("human_user_name", "").put("human_user_role", "")
                }
                true
            }.getOrDefault(false)
            if (!invalidated) {
                status.text = "Could not safely invalidate local credentials. Keep this device offline and contact an authorized operator."
                return@setOnClickListener
            }
            stopService(Intent(this, LocationTrackingService::class.java))
            WorkManager.getInstance(this).cancelUniqueWork("rescueiq-field-telemetry-sync")
            WorkManager.getInstance(this).cancelUniqueWork("rescueiq-field-telemetry-sync-once")
            val erased = store.clear()
            token.text.clear()
            device.text.clear()
            status.text = if (erased) {
                "Local credentials and queued telemetry erased; sync cancelled. Re-enrol with an authorized operator."
            } else {
                "Could not fully erase local encrypted state. Keep this device offline and contact an authorized operator."
            }
        } })
        setContentView(root)
        schedulePeriodicSync(state.optString("api_base"), state.optString("token").isNotBlank())
        if (intent.getBooleanExtra(EXTRA_OPEN_DISPATCH_INBOX, false)) {
            root.post { showDispatchInbox() }
        }
    }
    private fun signInHuman() {
        val base = api.text.toString().trim().trimEnd('/')
        val parsed = runCatching { URI(base) }.getOrNull()
        val email = humanEmail.text.toString().trim()
        val password = humanPassword.text.toString()
        if (parsed?.scheme != "https" || parsed.host.isNullOrBlank() ||
            parsed.userInfo != null || parsed.query != null || parsed.fragment != null ||
            email.isBlank() || email.length > 254 || password.isBlank() || password.length > 128) {
            status.text = "Enter the trusted HTTPS API address and valid account credentials."
            return
        }
        val body = JSONObject().put("email", email).put("password", password)
            .toString().toRequestBody("application/json".toMediaType())
        val request = Request.Builder().url(base + "/api/network/mobile/session")
            .post(body).header("Accept", "application/json").build()
        status.text = "Signing in securely…"
        httpClient.newCall(request).enqueue(object : Callback {
            override fun onFailure(call: Call, error: IOException) {
                runOnUiThread { status.text = "Sign-in network error. Check the API address and connection." }
            }
            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val result = runCatching { JSONObject(it.body?.string().orEmpty()) }.getOrNull()
                    if (!it.isSuccessful || result == null) {
                        val code = it.code
                        val errorText = result?.optString("error").orEmpty()
                        runOnUiThread { status.text = if (errorText.isNotBlank()) errorText else "Sign-in failed (" + code + ")." }
                        return
                    }
                    val cookieName = result.optString("session_cookie_name", "session")
                    val cookie = it.headers("Set-Cookie").firstOrNull()?.substringBefore(";")?.trim().orEmpty()
                    if (!cookie.startsWith(cookieName + "=")) {
                        runOnUiThread { status.text = "Server did not return a secure session cookie. Sign-in was not saved." }
                        return
                    }
                    if (result.optBoolean("mfa_required")) {
                        val saved = runCatching {
                            store.update { current ->
                                current.put("human_mfa_pending_cookie", cookie)
                                    .put("human_session_cookie", "")
                                    .put("human_csrf_token", "")
                                    .put("human_user_id", "")
                                    .put("human_user_name", "")
                                    .put("human_user_role", "")
                            }
                        }.isSuccess
                        runOnUiThread {
                            humanPassword.text.clear()
                            humanMfaCode.text.clear()
                            status.text = if (saved) "Password accepted. Enter your authenticator code or an unused recovery code, then verify MFA."
                                else "Could not securely store the MFA challenge. Please retry."
                        }
                        return
                    }
                    val csrf = result.optString("csrf_token")
                    val user = result.optJSONObject("user")
                    if (csrf.isBlank() || user == null) {
                        runOnUiThread { status.text = "Server did not return a complete secure session. Sign-in was not saved." }
                        return
                    }
                    val saved = runCatching {
                        store.update { current ->
                            current.put("human_session_cookie", cookie)
                                .put("human_mfa_pending_cookie", "")
                                .put("human_csrf_token", csrf)
                                .put("human_user_id", user.optString("id"))
                                .put("human_user_name", user.optString("name"))
                                .put("human_user_role", user.optString("role"))
                        }
                    }.isSuccess
                    val displayName = user.optString("name")
                    runOnUiThread {
                        humanPassword.text.clear()
                        status.text = if (saved) "Signed in as " + displayName + ". Human session stored encrypted; device credential remains separate."
                            else "Could not securely store the human session. Please retry."
                    }
                }
            }
        })
    }

    private fun verifyHumanMfa() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val base = api.text.toString().trim().trimEnd('/')
        val pendingCookie = state.optString("human_mfa_pending_cookie")
        val code = humanMfaCode.text.toString().trim()
        if (pendingCookie.isBlank() || code.isBlank() || code.length > 64) {
            status.text = "Complete password sign-in and enter an authenticator or recovery code first."
            return
        }
        val body = JSONObject().put("code", code)
            .toString().toRequestBody("application/json".toMediaType())
        val request = Request.Builder().url(base + "/api/network/mobile/session/mfa")
            .post(body).header("Cookie", pendingCookie)
            .header("Accept", "application/json").build()
        status.text = "Verifying MFA securely…"
        httpClient.newCall(request).enqueue(object : Callback {
            override fun onFailure(call: Call, error: IOException) {
                runOnUiThread { status.text = "MFA verification network error. The challenge remains pending until it expires." }
            }
            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val result = runCatching { JSONObject(it.body?.string().orEmpty()) }.getOrNull()
                    if (!it.isSuccessful || result == null || !result.optBoolean("authenticated")
                        || !result.optBoolean("mfa_verified")) {
                        val message = result?.optString("error").orEmpty().ifBlank { "MFA verification failed (" + it.code + ")." }
                        runOnUiThread { status.text = message }
                        return
                    }
                    val cookieName = result.optString("session_cookie_name", "session")
                    val cookie = it.headers("Set-Cookie").firstOrNull()?.substringBefore(";")?.trim().orEmpty()
                    val csrf = result.optString("csrf_token")
                    val user = result.optJSONObject("user")
                    if (!cookie.startsWith(cookieName + "=") || csrf.isBlank() || user == null) {
                        runOnUiThread { status.text = "MFA succeeded but the server session response was incomplete. Sign in again." }
                        return
                    }
                    val saved = runCatching {
                        store.update { current ->
                            current.put("human_session_cookie", cookie)
                                .put("human_mfa_pending_cookie", "")
                                .put("human_csrf_token", csrf)
                                .put("human_user_id", user.optString("id"))
                                .put("human_user_name", user.optString("name"))
                                .put("human_user_role", user.optString("role"))
                        }
                    }.isSuccess
                    runOnUiThread {
                        humanMfaCode.text.clear()
                        status.text = if (saved) "MFA verified. Signed in as " + user.optString("name") + "."
                            else "MFA verified, but encrypted session storage failed. Sign in again."
                    }
                }
            }
        })
    }

    private fun signOutHuman() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val base = api.text.toString().trim().trimEnd('/')
        val cookie = state.optString("human_session_cookie")
        if (cookie.isNotBlank() && base.isNotBlank()) {
            val request = Request.Builder().url(base + "/api/network/mobile/session/logout")
                .post("{}".toRequestBody("application/json".toMediaType()))
                .header("Cookie", cookie).header("Accept", "application/json").build()
            httpClient.newCall(request).enqueue(object : Callback {
                override fun onFailure(call: Call, error: IOException) {}
                override fun onResponse(call: Call, response: Response) { response.close() }
            })
        }
        runCatching {
            store.update { current ->
                current.put("human_session_cookie", "").put("human_mfa_pending_cookie", "").put("human_csrf_token", "")
                    .put("human_user_id", "").put("human_user_name", "").put("human_user_role", "")
            }
        }.onSuccess { runOnUiThread { status.text = "Human session cleared from this device." } }
            .onFailure { runOnUiThread { status.text = "Could not clear encrypted human session." } }
    }

    private data class HumanOffer(val id: String, val title: String, val organization: String)

    private fun openHumanOffers() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val cookie = state.optString("human_session_cookie")
        val base = api.text.toString().trim().trimEnd('/')
        if (cookie.isBlank() || base.isBlank()) {
            status.text = "Sign in as an organization dispatcher first."
            return
        }
        status.text = "Loading offers for your active organizations…"
        Thread {
            try {
                val orgRequest = Request.Builder().url(base + "/api/network/organizations?limit=500")
                    .header("Cookie", cookie).header("Accept", "application/json").build()
                val orgResponse = httpClient.newCall(orgRequest).execute()
                val orgBody = orgResponse.use {
                    if (!it.isSuccessful) throw IOException("Organization access denied (" + it.code + ").")
                    it.body?.string().orEmpty()
                }
                val orgs = JSONObject(orgBody).optJSONArray("organizations") ?: JSONArray()
                val offers = mutableListOf<HumanOffer>()
                for (index in 0 until orgs.length()) {
                    val org = orgs.optJSONObject(index) ?: continue
                    val role = org.optString("member_role").uppercase()
                    if (org.optString("status") != "ACTIVE" ||
                        org.optString("membership_status") != "ACTIVE" ||
                        role !in setOf("OWNER", "ADMIN", "DISPATCHER")) continue
                    val orgId = org.optString("id_string").ifBlank { org.optString("id") }
                    if (orgId.isBlank()) continue
                    val request = Request.Builder()
                        .url(base + "/api/network/dispatch-requests?organization_id=" + orgId + "&limit=500")
                        .header("Cookie", cookie).header("Accept", "application/json").build()
                    val response = httpClient.newCall(request).execute()
                    val body = response.use {
                        if (!it.isSuccessful) throw IOException("Offer access denied (" + it.code + ").")
                        it.body?.string().orEmpty()
                    }
                    val rows = JSONObject(body).optJSONArray("dispatch_requests") ?: JSONArray()
                    for (rowIndex in 0 until rows.length()) {
                        val offer = rows.optJSONObject(rowIndex) ?: continue
                        if (offer.optString("status") == "PENDING") {
                            val id = offer.optString("id_string").ifBlank { offer.optString("id") }
                            if (id.isNotBlank()) {
                                offers.add(HumanOffer(
                                    id,
                                    "Offer #" + id + " · " + offer.optString("severity") + " · " + offer.optString("title"),
                                    org.optString("name")
                                ))
                            }
                        }
                    }
                }
                runOnUiThread {
                    if (offers.isEmpty()) {
                        status.text = "No pending offers are available to your active dispatcher memberships."
                    } else {
                        val labels = offers.map { offer -> offer.title + "\n" + offer.organization }.toTypedArray()
                        AlertDialog.Builder(this).setTitle("Pending organization offers")
                            .setItems(labels) { _, which -> showHumanOfferDecision(offers[which]) }
                            .setNegativeButton("Close", null).show()
                        status.text = offers.size.toString() + " pending offer(s) loaded."
                    }
                }
            } catch (error: Exception) {
                val message = error.message ?: "Could not load organization offers."
                runOnUiThread { status.text = message }
            }
        }.start()
    }

    private fun showHumanOfferDecision(offer: HumanOffer) {
        val note = EditText(this).apply { hint = "Response note (optional)" }
        AlertDialog.Builder(this).setTitle(offer.title).setMessage(offer.organization)
            .setView(note)
            .setPositiveButton("Accept") { _, _ -> submitHumanOfferDecision(offer, "ACCEPT", note.text.toString()) }
            .setNegativeButton("Reject") { _, _ -> submitHumanOfferDecision(offer, "REJECT", note.text.toString()) }
            .setNeutralButton("Cancel", null).show()
    }

    private fun submitHumanOfferDecision(offer: HumanOffer, decision: String, note: String) {
        val offerId = offer.id
        val boundedNote = note.take(1000)
        val actorUserId = runCatching { store.read().optString("human_user_id") }.getOrDefault("")
        if (actorUserId.toLongOrNull()?.let { it > 0 } != true) {
            status.text = "Sign in as the authorized organization member before responding."
            return
        }
        try {
            store.update { state ->
                require(state.optString("human_user_id") == actorUserId) {
                    "The signed-in account changed. Sign in again before submitting this decision."
                }
                val queue = state.optJSONArray("human_decision_queue") ?: JSONArray()
                var existing = false
                for (index in 0 until queue.length()) {
                    val item = queue.optJSONObject(index) ?: continue
                    if (item.optString("offer_id") == offerId) {
                        require(item.optString("actor_user_id") == actorUserId &&
                            item.optString("decision") == decision && item.optString("note") == boundedNote) {
                            "A different account or response for this offer is already waiting for synchronization. Reconcile it first."
                        }
                        existing = true
                    }
                }
                if (!existing) {
                    require(queue.length() < 50) { "Offline decision queue is full. Retry pending decisions before adding another." }
                    queue.put(JSONObject().put("offer_id", offerId).put("actor_user_id", actorUserId)
                        .put("decision", decision).put("note", boundedNote))
                }
                state.put("human_decision_queue", queue)
            }
        } catch (error: Exception) {
            status.text = error.message ?: "Could not securely queue the human decision."
            return
        }
        sendHumanDecision(offerId, actorUserId, decision, boundedNote)
    }

    private fun retryPendingHumanDecisions() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val queue = state.optJSONArray("human_decision_queue") ?: JSONArray()
        if (queue.length() == 0) {
            status.text = "No pending human decisions need synchronization."
            return
        }
        val currentUserId = state.optString("human_user_id")
        if (state.optString("human_session_cookie").isBlank() || currentUserId.isBlank()) {
            status.text = "Sign in again before retrying queued human decisions."
            return
        }
        val eligible = mutableListOf<JSONObject>()
        for (index in 0 until queue.length()) {
            val item = queue.optJSONObject(index) ?: continue
            if (item.optString("actor_user_id") == currentUserId) eligible.add(item)
        }
        if (eligible.isEmpty()) {
            status.text = "Pending decisions belong to a different account. Sign in with the original responder account to retry them."
            return
        }
        status.text = "Retrying " + eligible.size + " pending decision(s)…"
        for (item in eligible) {
            sendHumanDecision(item.optString("offer_id"), currentUserId,
                item.optString("decision"), item.optString("note"))
        }
    }

    private fun sendHumanDecision(offerId: String, actorUserId: String, decision: String, note: String) {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        if (state.optString("human_user_id") != actorUserId) {
            status.text = "The queued decision belongs to another account. Sign in with that account to retry."
            return
        }
        val cookie = state.optString("human_session_cookie")
        val csrf = state.optString("human_csrf_token")
        val base = api.text.toString().trim().trimEnd('/')
        if (cookie.isBlank() || csrf.isBlank()) {
            status.text = "Human session expired. Sign in again; the queued decision is preserved."
            return
        }
        val body = JSONObject().put("decision", decision).put("note", note)
            .toString().toRequestBody("application/json".toMediaType())
        val request = Request.Builder()
            .url(base + "/api/network/dispatch-requests/" + offerId + "/decision")
            .post(body).header("Cookie", cookie).header("X-CSRFToken", csrf)
            .header("Accept", "application/json").build()
        httpClient.newCall(request).enqueue(object : Callback {
            override fun onFailure(call: Call, error: IOException) {
                runOnUiThread {
                    status.text = "Decision for offer #" + offerId + " is safely queued. Use Retry pending human decisions when online."
                }
            }
            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val responseText = it.body?.string().orEmpty()
                    val result = runCatching { JSONObject(responseText) }.getOrNull()
                    val code = it.code
                    val success = it.isSuccessful
                    val message = result?.optString("error").orEmpty()
                    if (success) {
                        runCatching {
                            store.update { current ->
                                val currentQueue = current.optJSONArray("human_decision_queue") ?: JSONArray()
                                val remaining = JSONArray()
                                for (index in 0 until currentQueue.length()) {
                                    val item = currentQueue.optJSONObject(index) ?: continue
                                    if (item.optString("offer_id") != offerId) remaining.put(item)
                                }
                                current.put("human_decision_queue", remaining)
                            }
                        }
                    }
                    runOnUiThread {
                        status.text = if (success) {
                            "Offer #" + offerId + ": " + decision + " recorded. Human administrator confirmation is still required."
                        } else if (message.isNotBlank()) {
                            "Offer #" + offerId + " remains queued: " + message
                        } else {
                            "Offer #" + offerId + " remains queued after response " + code + ". Retry when online."
                        }
                    }
                }
            }
        })
    }

    private data class HumanUnit(val id: String, val name: String, val availability: String, val role: String, val organization: String)

    private fun openUnitAvailability() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val cookie = state.optString("human_session_cookie")
        val base = api.text.toString().trim().trimEnd('/')
        if (cookie.isBlank() || base.isBlank()) {
            status.text = "Sign in as an organization member first."
            return
        }
        status.text = "Loading response units…"
        Thread {
            try {
                val request = Request.Builder().url(base + "/api/network/organizations?limit=500")
                    .header("Cookie", cookie).header("Accept", "application/json").build()
                val response = httpClient.newCall(request).execute()
                val body = response.use {
                    if (!it.isSuccessful) throw IOException("Organization access denied (" + it.code + ").")
                    it.body?.string().orEmpty()
                }
                val orgs = JSONObject(body).optJSONArray("organizations") ?: JSONArray()
                val units = mutableListOf<HumanUnit>()
                for (index in 0 until orgs.length()) {
                    val org = orgs.optJSONObject(index) ?: continue
                    val role = org.optString("member_role").uppercase()
                    if (org.optString("status") != "ACTIVE" ||
                        org.optString("membership_status") != "ACTIVE" ||
                        role !in setOf("OWNER", "ADMIN", "DISPATCHER", "DRIVER")) continue
                    val orgId = org.optString("id_string").ifBlank { org.optString("id") }
                    if (orgId.isBlank()) continue
                    val unitsRequest = Request.Builder()
                        .url(base + "/api/network/organizations/" + orgId + "/units?limit=500")
                        .header("Cookie", cookie).header("Accept", "application/json").build()
                    val unitsResponse = httpClient.newCall(unitsRequest).execute()
                    val unitsBody = unitsResponse.use {
                        if (!it.isSuccessful) throw IOException("Unit access denied (" + it.code + ").")
                        it.body?.string().orEmpty()
                    }
                    val rows = JSONObject(unitsBody).optJSONArray("units") ?: JSONArray()
                    for (unitIndex in 0 until rows.length()) {
                        val unit = rows.optJSONObject(unitIndex) ?: continue
                        val id = unit.optString("id_string").ifBlank { unit.optString("id") }
                        if (id.isNotBlank()) units.add(HumanUnit(
                            id, unit.optString("unit_name"), unit.optString("availability"),
                            role, org.optString("name")
                        ))
                    }
                }
                runOnUiThread {
                    if (units.isEmpty()) {
                        status.text = "No response units are available to your active memberships."
                    } else {
                        val labels = units.map { unit ->
                            unit.name + " · " + unit.availability + "\n" + unit.organization + " (" + unit.role + ")"
                        }.toTypedArray()
                        AlertDialog.Builder(this).setTitle("Response-unit availability")
                            .setItems(labels) { _, which -> showUnitAvailabilityChoices(units[which]) }
                            .setNegativeButton("Close", null).show()
                        status.text = units.size.toString() + " response unit(s) loaded."
                    }
                }
            } catch (error: Exception) {
                val message = error.message ?: "Could not load response units."
                runOnUiThread { status.text = message }
            }
        }.start()
    }

    private fun showUnitAvailabilityChoices(unit: HumanUnit) {
        val choices = if (unit.role == "DRIVER") {
            arrayOf("AVAILABLE", "OFFLINE")
        } else {
            arrayOf("AVAILABLE", "OFFLINE", "MAINTENANCE")
        }
        AlertDialog.Builder(this).setTitle(unit.name)
            .setMessage("Current status: " + unit.availability + "\nSelect the new status. AVAILABLE requires a fresh GPS fix.")
            .setItems(choices) { _, which -> updateHumanUnitAvailability(unit, choices[which]) }
            .setNegativeButton("Cancel", null).show()
    }

    private fun updateHumanUnitAvailability(unit: HumanUnit, availability: String) {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted state unavailable."
            return
        }
        val cookie = state.optString("human_session_cookie")
        val csrf = state.optString("human_csrf_token")
        val base = api.text.toString().trim().trimEnd('/')
        if (cookie.isBlank() || csrf.isBlank()) {
            status.text = "Human session expired. Sign in again."
            return
        }
        val body = JSONObject().put("availability", availability)
            .toString().toRequestBody("application/json".toMediaType())
        val request = Request.Builder().url(base + "/api/network/units/" + unit.id + "/availability")
            .post(body).header("Cookie", cookie).header("X-CSRFToken", csrf)
            .header("Accept", "application/json").build()
        status.text = "Updating " + unit.name + "…"
        httpClient.newCall(request).enqueue(object : Callback {
            override fun onFailure(call: Call, error: IOException) {
                runOnUiThread { status.text = "Availability update failed due to a network error. Refresh and retry." }
            }
            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val result = runCatching { JSONObject(it.body?.string().orEmpty()) }.getOrNull()
                    val code = it.code
                    val success = it.isSuccessful
                    val errorText = result?.optString("error").orEmpty()
                    runOnUiThread {
                        status.text = if (success) {
                            unit.name + " availability updated to " + availability + "."
                        } else if (errorText.isNotBlank()) errorText
                        else "Availability update failed (" + code + ")."
                    }
                }
            }
        })
    }

    private fun scanSetupQr() {
        status.text = "Opening secure QR scanner…"
        GmsBarcodeScanning.getClient(this).startScan()
            .addOnSuccessListener { barcode ->
                val raw = barcode.rawValue.orEmpty()
                if (raw.isBlank() || raw.length > 8192) {
                    status.text = "The QR code did not contain valid RescueIQ setup details."
                    return@addOnSuccessListener
                }
                setupBundle.setText(raw)
                importSetupBundle()
            }
            .addOnCanceledListener {
                status.text = "QR scanning cancelled. Existing device credentials were not changed."
            }
            .addOnFailureListener {
                status.text = "QR scanner unavailable. Use Import setup details to paste the setup JSON."
            }
    }

    private fun importSetupBundle() {
        val raw = setupBundle.text.toString().trim()
        if (raw.isBlank() || raw.length > 8192) {
            status.text = "Paste the complete setup details JSON copied from the Network portal."
            return
        }
        val data = runCatching { JSONObject(raw) }.getOrNull()
        val base = data?.optString("api_base").orEmpty()
        val id = data?.optString("device_id").orEmpty()
        val bearer = data?.optString("token").orEmpty()
        val parsedBase = runCatching { URI(base) }.getOrNull()
        if (parsedBase?.scheme != "https" || parsedBase.host.isNullOrBlank() ||
            parsedBase.userInfo != null || parsedBase.query != null || parsedBase.fragment != null ||
            id.toLongOrNull()?.let { it > 0 } != true || bearer.isBlank() || bearer.length > 512) {
            status.text = "Setup details are invalid. Re-copy them from the authorized Network enrollment panel."
            return
        }
        api.setText(base)
        device.setText(id)
        token.setText(bearer)
        setupBundle.text.clear()
        saveCredentials()
    }

    private fun saveCredentials() {
        val base = api.text.toString().trim().trimEnd('/')
        val id = device.text.toString().trim()
        val bearer = token.text.toString().trim()
        val parsedDeviceId = id.toLongOrNull()
        val parsedBase = runCatching { URI(base) }.getOrNull()
        if (parsedBase?.scheme != "https" || parsedBase.host.isNullOrBlank() ||
            parsedBase.userInfo != null || parsedBase.query != null || parsedBase.fragment != null ||
            parsedDeviceId == null || parsedDeviceId <= 0 || bearer.isBlank()) {
            status.text = "Enter a valid HTTPS API origin/path without embedded credentials, query or fragment, a numeric device ID and one-time token."; return
        }
        try {
            store.update { current ->
                val existingDevice = current.optString("device_id")
                val existingBase = current.optString("api_base").trimEnd('/')
                val existingToken = current.optString("token")
                val queued = current.optJSONArray("queue")?.length() ?: 0
                require(existingDevice.isBlank() || existingDevice == id || queued == 0) {
                    "Sync or securely export the pending queue before changing the enrolled device."
                }
                require(existingToken.isBlank() || existingDevice != id || existingBase.isBlank() || existingBase == base) {
                    "The API address cannot be changed for an enrolled device. Sign out and ask an authorized operator to re-enrol it at the trusted address."
                }
                current.put("api_base", base).put("device_id", id).put("token", bearer)
                if (!current.has("sequence")) current.put("sequence", 0)
                if (!current.has("queue")) current.put("queue", JSONArray())
                current
            }
        } catch (error: Exception) {
            status.text = "Could not securely save credentials: " + (error.message ?: "encrypted storage error")
            return
        }
        token.text.clear()
        schedulePeriodicSync(base, true)
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 43)
        }
        status.text = "Credentials saved encrypted. Token input cleared from the screen. Allow notifications to receive confirmed dispatch alerts."
    }
    private fun startTracking() {
        val permissions = mutableListOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) permissions.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = permissions.filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 42)
            status.text = "Grant location and notification permissions, then tap Start GPS sharing again."
            return
        }
        val state = runCatching { store.read() }.getOrElse { status.text = "Secure device state unavailable."; return }
        if (state.optString("token").isBlank()) { status.text = "Save device credentials before sharing GPS."; return }
        val intent = Intent(this, LocationTrackingService::class.java).setAction(LocationTrackingService.ACTION_START)
        ContextCompat.startForegroundService(this, intent)
        status.text = "Continuous GPS sharing started. Use Stop GPS sharing to end it."
    }
    private fun stopTracking() {
        stopService(Intent(this, LocationTrackingService::class.java))
        status.text = "GPS sharing stopped."
    }
    private fun capture() {
        val currentState = runCatching { store.read() }.getOrElse {
            status.text = "Secure device state unavailable."
            return
        }
        val captureToken = currentState.optString("token")
        val captureDeviceId = currentState.optString("device_id")
        val captureApiBase = currentState.optString("api_base").trimEnd('/')
        if (captureToken.isBlank() || captureDeviceId.toLongOrNull()?.let { it > 0 } != true ||
            captureApiBase.isBlank()) {
            status.text = "Save active device credentials and a trusted API address before capturing a location."
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION), 41)
            status.text = "Allow location access, then tap Capture again."; return
        }
        locationClient.lastLocation.addOnSuccessListener { location ->
            if (location == null) { status.text = "No recent GPS fix. Move outdoors and retry."; return@addOnSuccessListener }
            if (!location.latitude.isFinite() || !location.longitude.isFinite() ||
                location.latitude !in -90.0..90.0 || location.longitude !in -180.0..180.0 ||
                !location.hasAccuracy() || !location.accuracy.isFinite() || location.accuracy !in 0f..500f ||
                location.time <= 0L || location.time > System.currentTimeMillis() + 120_000L || System.currentTimeMillis() - location.time > 120_000L) {
                status.text = "GPS fix is invalid, too inaccurate or older than two minutes. Retry for a fresh fix."
                return@addOnSuccessListener
            }
            runCatching {
                var capturedSequence = 0L
                store.update { state ->
                    require(state.optString("token") == captureToken &&
                        state.optString("device_id") == captureDeviceId &&
                        state.optString("api_base").trimEnd('/') == captureApiBase) {
                        "Device enrollment changed while GPS was being read. Retry the capture for the current device."
                    }
                    val queue = state.optJSONArray("queue") ?: JSONArray()
                    require(queue.length() < 500) { "Offline queue is full. Sync before capturing more locations." }
                    val previousSequence = state.optLong("sequence", 0)
                    require(previousSequence in 0 until Long.MAX_VALUE) { "Telemetry sequence is exhausted or invalid." }
                    capturedSequence = previousSequence + 1
                    queue.put(JSONObject().put("sequence", capturedSequence).put("latitude", location.latitude)
                        .put("longitude", location.longitude).put("accuracy", location.accuracy.toDouble())
                        .put("recorded_at", java.time.Instant.ofEpochMilli(location.time).toString()))
                    state.put("sequence", capturedSequence).put("queue", queue)
                }
                status.text = "Location queued securely · sequence $capturedSequence · waiting for server acknowledgement."
            }.onFailure { status.text = it.message ?: "Could not queue location." }
        }.addOnFailureListener { status.text = "GPS unavailable: ${it.message}" }
    }
    private fun showDispatchInbox() {
        val state = runCatching { store.read() }.getOrElse {
            status.text = "Encrypted device state is unavailable."
            return
        }
        val inbox = state.optJSONArray("dispatch_inbox") ?: JSONArray()
        val offers = state.optJSONArray("offer_inbox") ?: JSONArray()
        if (inbox.length() == 0 && offers.length() == 0) {
            status.text = "No dispatch assignments or incoming offers are stored on this device yet. Sync when online to refresh."
            return
        }
        val details = StringBuilder()
        for (index in offers.length() - 1 downTo 0) {
            val offer = offers.optJSONObject(index) ?: continue
            details.append("ORGANIZATION OFFER #")
                .append(offer.optLong("offer_id", 0L)).append(" · ")
                .append(offer.optString("status", "PENDING")).append("\n")
                .append("Incident #").append(offer.optLong("incident_id", 0L)).append("\n")
                .append(offer.optString("title", "Emergency incident")).append("\n")
                .append(offer.optString("severity")).append(" · ")
                .append(offer.optString("category")).append("\n")
                .append(offer.optString("location")).append("\n")
            val description = offer.optString("description").take(1200)
            if (description.isNotBlank()) details.append(description).append("\n")
            if (offer.optString("dispatch_message").isNotBlank()) {
                details.append("Dispatcher: ").append(offer.optString("dispatch_message")).append("\n")
            }
            if (offer.optString("response_note").isNotBlank()) {
                details.append("Organization response: ").append(offer.optString("response_note")).append("\n")
            }
            if (offer.optString("unit_id").isNotBlank() && offer.optString("unit_id") != "null") {
                details.append("Assigned unit: ").append(offer.optString("unit_id")).append("\n")
            }
            if (offer.optString("status", "PENDING") == "PENDING") {
                details.append("Decision required from an authorized organization dispatcher in the Network portal.\n")
            }
                .append("\n────────────────────────\n\n")
        }
        for (index in inbox.length() - 1 downTo 0) {
            val item = inbox.optJSONObject(index) ?: continue
            val incidentId = item.optLong("incident_id", 0L)
            details.append("INCIDENT #").append(incidentId).append(" · ")
                .append(item.optString("status", "CONFIRMED")).append("\n")
                .append(item.optString("title", "Emergency incident")).append("\n")
                .append(item.optString("severity")).append(" · ")
                .append(item.optString("category")).append("\n")
                .append(item.optString("location")).append("\n")
            val description = item.optString("description").take(1200)
            if (description.isNotBlank()) details.append(description).append("\n")
            val latitude = item.opt("latitude")
            val longitude = item.opt("longitude")
            if (latitude is Number && longitude is Number) {
                details.append("Coordinates: ").append(latitude).append(", ").append(longitude).append("\n")
            }
            if (item.optString("confirmed_at").isNotBlank()) {
                details.append("Confirmed: ").append(item.optString("confirmed_at")).append("\n")
            }
            if (item.optString("dispatch_message").isNotBlank()) {
                details.append("Dispatcher: ").append(item.optString("dispatch_message")).append("\n")
            }
            if (item.optString("confirmation_note").isNotBlank()) {
                details.append("Confirmation: ").append(item.optString("confirmation_note")).append("\n")
            }
            details.append("\n────────────────────────\n\n")
        }
        AlertDialog.Builder(this)
             .setTitle("Dispatch inbox · ${offers.length()} offers · ${inbox.length()} confirmed")
            .setMessage(details.toString())
            .setPositiveButton("Close", null)
            .show()
    }

    private fun schedulePeriodicSync(base: String, enrolled: Boolean) {
        val workManager = WorkManager.getInstance(this)
        if (!enrolled || base.isBlank()) {
            workManager.cancelUniqueWork("rescueiq-field-telemetry-sync")
            return
        }
        val constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
        val work = PeriodicWorkRequestBuilder<TelemetryWorker>(15, TimeUnit.MINUTES)
            .setInputData(workDataOf("api_base" to base)).setConstraints(constraints)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS).build()
        workManager.enqueueUniquePeriodicWork(
            "rescueiq-field-telemetry-sync", ExistingPeriodicWorkPolicy.UPDATE, work
        )
    }
    private fun scheduleSync() {
        val state = runCatching { store.read() }.getOrElse { status.text = "Secure state unavailable."; return }
        if (state.optString("token").isBlank()) { status.text = "Save device credentials first."; return }
        val constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
        val work = OneTimeWorkRequestBuilder<TelemetryWorker>()
            .setInputData(workDataOf("api_base" to state.optString("api_base"))).setConstraints(constraints)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS).build()
        WorkManager.getInstance(this).enqueueUniqueWork(
            "rescueiq-field-telemetry-sync-once", ExistingWorkPolicy.KEEP, work
        )
        status.text = "Sync scheduled. " + (state.optJSONArray("queue")?.length() ?: 0) + " queued point(s) remain encrypted until acknowledged." + if (state.optString("sync_error").isNotBlank()) " Previous sync issue: " + state.optString("sync_error") else ""
    }
}
