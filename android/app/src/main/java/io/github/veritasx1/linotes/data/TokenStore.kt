package io.github.veritasx1.linotes.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import io.github.veritasx1.linotes.logged
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Keeps the session token encrypted with a key that never leaves the Android Keystore. */
class TokenStore(context: Context) {
    private val prefs = context.getSharedPreferences("account", Context.MODE_PRIVATE)
    private val alias = "linotes-token"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    /** [next]: beside the one that counts, until [nextCounts]. On the disk when this returns. */
    fun save(token: String, next: Boolean = false) {
        try {
            saveEncrypted(token, if (next) "next-" else "")
        } catch (error: Exception) {
            // Without a working keystore (e.g. in tests) the token is not stored.
            logged("Token not stored", error)
        }
    }

    private fun saveEncrypted(token: String, slot: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val sealed = cipher.doFinal(token.toByteArray())
        prefs.edit()
            .putString(slot + "iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .putString(slot + "token", Base64.encodeToString(sealed, Base64.NO_WRAP))
            .commit()
    }

    fun nextCounts() {
        val iv = prefs.getString("next-iv", null) ?: return
        prefs.edit().putString("iv", iv).putString("token", prefs.getString("next-token", null)).remove("next-iv").remove("next-token").commit()
    }

    /** Opens what was put aside when another device changed the notes password (SyncEngine.keepSpare), nothing else. */
    var spareKey: ByteArray?
        get() = read("spare-")?.let { Base64.decode(it, Base64.NO_WRAP) }
        set(key) {
            if (key == null) prefs.edit().remove("spare-iv").remove("spare-token").commit()
            else try { saveEncrypted(Base64.encodeToString(key, Base64.NO_WRAP), "spare-") } catch (error: Exception) { logged("Key not stored", error) }
        }

    fun load(next: Boolean = false): String? = read(if (next) "next-" else "")

    private fun read(slot: String): String? {
        val iv = prefs.getString(slot + "iv", null) ?: return null
        val sealed = prefs.getString(slot + "token", null) ?: return null
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)))
            cipher.doFinal(Base64.decode(sealed, Base64.NO_WRAP)).decodeToString()
        } catch (error: Exception) {
            null
        }
    }

    fun clear() = prefs.edit().clear().apply()
}
