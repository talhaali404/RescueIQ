package org.rescueiq.fielddevice

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.URI
import java.math.BigDecimal
import java.time.OffsetDateTime
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Stores credentials and telemetry only as AES-GCM ciphertext; key is non-exportable in Android Keystore. */
class SecureStore(private val file: File) {
    private val alias = "rescueiq-field-device-v1"
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }
    fun read(): JSONObject = synchronized(PROCESS_LOCK) {
        if (!file.exists()) return JSONObject().put("token", "").put("device_id", "").put("api_base", "").put("sequence", 0).put("queue", JSONArray())
        require(file.isFile && file.length() in 1..MAX_ENCRYPTED_STATE_BYTES) {
            "Encrypted device state has an invalid size; operator recovery is required."
        }
        val parts = file.readText().split(":")
        require(parts.size == 2 && parts[0].length <= 64 && parts[1].length <= MAX_ENCRYPTED_STATE_BYTES) {
            "Encrypted device state is corrupt; operator recovery is required."
        }
        require(parts.size == 2) { "Encrypted device state is corrupt; operator recovery is required." }
        val iv = Base64.decode(parts[0], Base64.NO_WRAP)
        val ciphertext = Base64.decode(parts[1], Base64.NO_WRAP)
        require(iv.size == GCM_IV_BYTES && ciphertext.size in GCM_TAG_BYTES..MAX_ENCRYPTED_STATE_BYTES.toInt()) {
            "Encrypted device state has invalid cryptographic parameters; operator recovery is required."
        }
        require(Base64.encodeToString(iv, Base64.NO_WRAP) == parts[0] &&
            Base64.encodeToString(ciphertext, Base64.NO_WRAP) == parts[1]) {
            "Encrypted device state contains non-canonical encoded data; operator recovery is required."
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
        val state = JSONObject(String(cipher.doFinal(ciphertext), Charsets.UTF_8))
        validateState(state)
        return state
    }
    /** Validate decoded state before credentials or queued telemetry drive operations. */
    private fun validateState(state: JSONObject) {
        require(state.opt("token") is String && state.opt("device_id") is String && state.opt("api_base") is String) {
            "Encrypted device state has invalid enrollment fields; operator recovery is required."
        }
        val token = state.getString("token")
        val deviceId = state.getString("device_id")
        require((token.isBlank() && deviceId.isBlank()) ||
            (token.isNotBlank() && token.length <= 200 && deviceId.toLongOrNull()?.let { it > 0 } == true)) {
            "Encrypted device enrollment is inconsistent; operator recovery is required."
        }
        val humanCookie = state.optString("human_session_cookie")
        val pendingHumanCookie = state.optString("human_mfa_pending_cookie")
        val pendingHumanCookieValid = pendingHumanCookie.matches(Regex("[A-Za-z0-9_-]{1,128}=[^;\\r\\n]{1,4096}"))
        val humanCsrf = state.optString("human_csrf_token")
        val humanUserId = state.optString("human_user_id")
        val humanName = state.optString("human_user_name")
        val humanRole = state.optString("human_user_role")
        val humanCookieValid = humanCookie.matches(Regex("[A-Za-z0-9_-]{1,128}=[^;\\r\\n]{1,4096}"))
        val humanCsrfValid = humanCsrf.isNotBlank() && humanCsrf.length <= 512 &&
            !humanCsrf.contains('\r') && !humanCsrf.contains('\n')
        require(humanCookie.length <= 8192 && pendingHumanCookie.length <= 8192 &&
            (pendingHumanCookie.isBlank() || pendingHumanCookieValid) &&
            !(pendingHumanCookie.isNotBlank() && humanCookie.isNotBlank()) &&
            humanName.length <= 160 && humanRole.length <= 32 &&
            !humanName.contains('\r') && !humanName.contains('\n') &&
            !humanRole.contains('\r') && !humanRole.contains('\n') &&
            ((humanCookie.isBlank() && humanCsrf.isBlank() && humanUserId.isBlank() &&
                humanName.isBlank() && humanRole.isBlank()) ||
                (humanCookieValid && humanCsrfValid &&
                    humanUserId.toLongOrNull()?.let { it > 0 } == true &&
                    humanName.isNotBlank() && humanRole.isNotBlank()))) {
            "Encrypted human session fields are invalid or inconsistent; sign in again."
        }
        val pendingHumanDecisions = state.optJSONArray("human_decision_queue") ?: JSONArray()
        require(pendingHumanDecisions.length() <= 50) {
            "Encrypted human decision retry queue exceeds its safe limit."
        }
        val seenHumanOfferIds = mutableSetOf<String>()
        for (index in 0 until pendingHumanDecisions.length()) {
            val item = pendingHumanDecisions.optJSONObject(index)
                ?: throw IllegalArgumentException("Encrypted human decision queue contains an invalid item.")
            val offerId = item.optString("offer_id")
            val actorUserId = item.optString("actor_user_id")
            val decision = item.optString("decision")
            val note = item.optString("note")
            require(offerId.toLongOrNull()?.let { it > 0 } == true &&
                actorUserId.toLongOrNull()?.let { it > 0 } == true &&
                decision in setOf("ACCEPT", "REJECT") && note.length <= 1000 &&
                seenHumanOfferIds.add(offerId)) {
                "Encrypted human decision queue contains invalid or duplicate offer decisions."
            }
        }
        val apiBase = state.getString("api_base")
        if (token.isBlank()) {
            require((state.optJSONArray("queue")?.length() ?: 0) == 0) {
                "Signed-out device state cannot retain queued telemetry."
            }
        } else {
            val parsedBase = runCatching { URI(apiBase) }.getOrNull()
            require(parsedBase?.scheme == "https" && !parsedBase.host.isNullOrBlank() &&
                parsedBase.userInfo == null && parsedBase.query == null && parsedBase.fragment == null &&
                apiBase == apiBase.trim().trimEnd('/')) {
                "Encrypted device API address is invalid or unsafe; operator recovery is required."
            }
        }
        val sequence = exactLong(state.opt("sequence"))
        require(sequence != null && sequence >= 0) { "Encrypted telemetry sequence is invalid." }
        val queue = state.opt("queue")
        require(queue is JSONArray && queue.length() <= MAX_QUEUED_POINTS) {
            "Encrypted telemetry queue is invalid or exceeds its safe limit."
        }
        var previousSequence = 0L
        for (index in 0 until queue.length()) {
            val point = queue.optJSONObject(index) ?: throw IllegalArgumentException("Encrypted telemetry queue contains an invalid point.")
            val pointSequence = exactLong(point.opt("sequence"))
                ?: throw IllegalArgumentException("Encrypted telemetry point has an invalid sequence.")
            val latitude = point.optDouble("latitude", Double.NaN)
            val longitude = point.optDouble("longitude", Double.NaN)
            val accuracy = point.optDouble("accuracy", Double.NaN)
            val recordedAt = point.optString("recorded_at")
            val timestampValid = runCatching { OffsetDateTime.parse(recordedAt) }.isSuccess
            require(pointSequence > previousSequence && pointSequence <= sequence!! &&
                latitude.isFinite() && latitude in -90.0..90.0 &&
                longitude.isFinite() && longitude in -180.0..180.0 &&
                accuracy.isFinite() && accuracy in 0.0..500.0 && timestampValid) {
                "Encrypted telemetry queue contains invalid or out-of-order location data."
            }
            previousSequence = pointSequence
        }
    }
    /** Reject fractional, overflowing or otherwise coercible JSON sequence values. */
    private fun exactLong(value: Any?): Long? {
        if (value !is Number) return null
        return runCatching { BigDecimal(value.toString()).longValueExact() }.getOrNull()
    }

    fun write(state: JSONObject) = synchronized(PROCESS_LOCK) {
        validateState(state)
        val plaintext = state.toString().toByteArray(Charsets.UTF_8)
        require(plaintext.size <= MAX_ENCRYPTED_STATE_BYTES) { "Encrypted device state exceeds the safe storage limit." }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val data = Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" +
            Base64.encodeToString(cipher.doFinal(plaintext), Base64.NO_WRAP)
        file.parentFile?.mkdirs()
        val temp = File(file.parentFile, file.name + ".tmp")
        try {
            FileOutputStream(temp).use { output ->
                output.write(data.toByteArray(Charsets.UTF_8))
                output.flush()
                output.fd.sync()
            }
            try {
                Files.move(temp.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
            } catch (_: Exception) {
                Files.move(temp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
        } finally {
            if (temp.exists()) temp.delete()
        }
    }
    /** Atomically read, transform and persist state across GPS callbacks and sync workers. */
    fun update(transform: (JSONObject) -> JSONObject): JSONObject = synchronized(PROCESS_LOCK) {
        val next = transform(read())
        write(next)
        next
    }

    /** Update only while the encrypted state still satisfies the caller's identity guard. */
    fun updateIf(predicate: (JSONObject) -> Boolean, transform: (JSONObject) -> JSONObject): JSONObject? = synchronized(PROCESS_LOCK) {
        val current = read()
        if (!predicate(current)) return null
        val next = transform(current)
        write(next)
        next
    }

    /** Remove encrypted state and any interrupted atomic-write temporary file. */
    fun clear() = synchronized(PROCESS_LOCK) {
        val temp = File(file.parentFile, file.name + ".tmp")
        val stateRemoved = !file.exists() || file.delete()
        val tempRemoved = !temp.exists() || temp.delete()
        stateRemoved && tempRemoved
    }

    companion object {
        private const val MAX_ENCRYPTED_STATE_BYTES = 4L * 1024L * 1024L
        private const val GCM_IV_BYTES = 12
        private const val GCM_TAG_BYTES = 16
        private const val MAX_QUEUED_POINTS = 500
        private val PROCESS_LOCK = Any()
    }
}
