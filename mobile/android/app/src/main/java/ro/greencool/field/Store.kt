package ro.greencool.field

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

object Vault {
    private const val alias="greencool-field"
    private fun key(): SecretKey {
        val ks=KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(alias,null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
            generateKey()
        }
    }
    @Synchronized fun read(ctx:Context): JSONObject {
        val encoded=ctx.getSharedPreferences("secure",Context.MODE_PRIVATE).getString("data",null) ?: return JSONObject()
        val raw=Base64.decode(encoded,Base64.NO_WRAP)
        val cipher=Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,raw.copyOfRange(0,12)))
        return JSONObject(String(cipher.doFinal(raw.copyOfRange(12,raw.size)),Charsets.UTF_8))
    }
    @Synchronized fun write(ctx:Context,data:JSONObject) {
        val cipher=Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE,key())
        val raw=cipher.iv+cipher.doFinal(data.toString().toByteArray(Charsets.UTF_8))
        check(ctx.getSharedPreferences("secure",Context.MODE_PRIVATE).edit().putString("data",Base64.encodeToString(raw,Base64.NO_WRAP)).commit())
    }
    @Synchronized fun edit(ctx:Context,block:(JSONObject)->Unit) { val data=read(ctx); block(data); write(ctx,data) }
}

class Api(private val ctx:Context) {
    fun getBytes(path:String):ByteArray {
        val state=Vault.read(ctx)
        val root=URL(state.getString("base").trimEnd('/'))
        require(root.protocol=="https" && root.host.isNotEmpty())
        val conn=URL(root.toString()+"/api/v1/"+path).openConnection() as HttpURLConnection
        conn.instanceFollowRedirects=false
        conn.connectTimeout=20000; conn.readTimeout=20000
        conn.setRequestProperty("Cookie",state.getString("cookie"))
        try {
            if (conn.responseCode!=200) error("Document indisponibil.")
            return conn.inputStream.use { it.readBytes() }
        } finally { conn.disconnect() }
    }
    fun bytes(path:String,data:ByteArray,media:String) {
        val state=Vault.read(ctx)
        val root=URL(state.getString("base").trimEnd('/'))
        require(root.protocol=="https" && root.host.isNotEmpty())
        val conn=URL(root.toString()+"/api/v1/"+path).openConnection() as HttpURLConnection
        conn.instanceFollowRedirects=false
        conn.connectTimeout=20000; conn.readTimeout=20000
        conn.requestMethod="POST"; conn.doOutput=true
        conn.setRequestProperty("X-GC-Dev","1")
        conn.setRequestProperty("Content-Type",media)
        conn.setRequestProperty("Cookie",state.getString("cookie"))
        try {
            conn.outputStream.use { it.write(data) }
            val status=conn.responseCode
            if (status !in 200..299) error("Sincronizare HTTP "+status)
        } finally { conn.disconnect() }
    }
    fun call(path:String,body:JSONObject?=null,baseOverride:String?=null): Any {
        val state=Vault.read(ctx)
        val base=(baseOverride ?: state.optString("base")).trimEnd('/')
        val root=URL(base)
        require(root.protocol=="https" && root.host.isNotEmpty()) { "Este necesară o adresă HTTPS." }
        val conn=URL("$base/api/v1/$path").openConnection() as HttpURLConnection
        conn.instanceFollowRedirects=false
        conn.connectTimeout=20000; conn.readTimeout=20000
        conn.setRequestProperty("X-GC-Dev","1")
        if (baseOverride==null) state.optString("cookie").takeIf { it.isNotEmpty() }?.let { conn.setRequestProperty("Cookie",it) }
        if (body!=null) {
            conn.requestMethod="POST"; conn.doOutput=true
            conn.setRequestProperty("Content-Type","application/json")
            conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        try {
            val status=conn.responseCode
            val text=(if (status in 200..299) conn.inputStream else conn.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            if (status !in 200..299) throw IllegalStateException(runCatching { JSONObject(text).optString("detail") }.getOrNull() ?: "HTTP $status")
            if (path=="auth/login") {
                val cookie=conn.getHeaderField("Set-Cookie")?.substringBefore(';') ?: error("Sesiune indisponibilă")
                Vault.edit(ctx) { it.put("cookie",cookie) }
            }
            if (text.isEmpty() || text=="null") return JSONObject()
            return org.json.JSONTokener(text).nextValue()
        } finally { conn.disconnect() }
    }
}

object GpsSync {
    @Synchronized fun flush(ctx:Context) {
        while (true) {
            val state=Vault.read(ctx)
            val points=state.optJSONArray("points") ?: return
            val gps=state.optString("gps")
            if (points.length()==0 || gps.isEmpty()) return
            val batch=org.json.JSONArray()
            val ids=mutableSetOf<String>()
            for (i in 0 until minOf(100,points.length())) {
                val p=points.getJSONObject(i); batch.put(p); ids.add(p.getString("id"))
            }
            Api(ctx).call("mobile/gps/$gps/points",JSONObject().put("points",batch))
            Vault.edit(ctx) { current ->
                val all=current.optJSONArray("points") ?: org.json.JSONArray()
                val remaining=org.json.JSONArray()
                for (i in 0 until all.length()) if (all.getJSONObject(i).getString("id") !in ids) remaining.put(all.getJSONObject(i))
                current.put("points",remaining)
            }
        }
    }
}
