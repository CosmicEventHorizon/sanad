package com.sanad.app.infrastructure.sync

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.io.File

/** No secret/service-role key is needed for the project's public database API. */
data class SupabaseConfig(val url: String, val publishableKey: String) {
    init { require(url.startsWith("https://") && publishableKey.startsWith("sb_publishable_")) }
    override fun toString() = "SupabaseConfig($url)"
    companion object {
        val DEFAULT = SupabaseConfig("https://bslcagbbapbcfvnzsvcd.supabase.co", "sb_publishable_v2JtwkwCjApLmJJpRGuOGw_L7HMwj6q")
        fun fromJson(raw: String): SupabaseConfig {
            val json=JSONObject(raw)
            return SupabaseConfig(json.getString("url"),json.getString("publishable_key"))
        }
    }
}

class SupabaseClient(val config: SupabaseConfig) {
    fun request(method: String, path: String, body: ByteArray? = null, contentType: String = "application/json", headers: Map<String,String> = emptyMap()): ByteArray {
        require(path.startsWith("/") && !path.startsWith("//"))
        val connection=URL(config.url.trimEnd('/')+path).openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects=false
            connection.requestMethod=method;connection.connectTimeout=15000;connection.readTimeout=30000
            connection.setRequestProperty("apikey",config.publishableKey)
            connection.setRequestProperty("Content-Type",contentType)
            headers.forEach(connection::setRequestProperty)
            if(body!=null) { connection.doOutput=true;connection.setFixedLengthStreamingMode(body.size);connection.outputStream.use { it.write(body) } }
            val code=connection.responseCode
            // Do not log response bodies containing patient data or credentials.
            check(code in 200..299) { "Supabase $method ${path.substringBefore('?')} failed (HTTP $code)" }
            return connection.inputStream.use { it.readBytes() }
        } finally { connection.disconnect() }
    }
    fun checkConnection() {
        for(table in listOf("Patient","Record")) request("GET","/rest/v1/$table?select=id&limit=0")
    }
    fun upsert(table: String, row: JSONObject, conflict: String = "id") {
        require(table in TABLES)
        request("POST","/rest/v1/$table?on_conflict=$conflict",row.toString().toByteArray(),headers=mapOf("Prefer" to "resolution=merge-duplicates,return=minimal"))
    }
    fun deleteChildren(table: String, recordId: String, discriminator: String, retained: List<String>) {
        require(table in CHILDREN && discriminator in listOf("anomaly_type","delivery_number","visit_number"))
        val filter=if(retained.isEmpty()) "" else "&$discriminator=not.in.("+retained.joinToString(",") { encode(it) }+")"
        request("DELETE","/rest/v1/$table?record_id=eq.${encode(recordId)}$filter")
    }
    fun uploadScan(key: String, file: File) {
        val path=key.split('/').joinToString("/") { encode(it) }
        val connection=URL(config.url.trimEnd('/')+"/storage/v1/object/sanad-scans/"+path).openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects=false;connection.requestMethod="POST";connection.connectTimeout=15000;connection.readTimeout=30000
            connection.setRequestProperty("apikey",config.publishableKey);connection.setRequestProperty("x-upsert","true")
            connection.setRequestProperty("Content-Type",when(file.extension.lowercase()) { "png"->"image/png";"webp"->"image/webp";"heic"->"image/heic";else->"image/jpeg" })
            connection.doOutput=true;connection.setFixedLengthStreamingMode(file.length())
            file.inputStream().use { input -> connection.outputStream.use { input.copyTo(it) } }
            check(connection.responseCode in 200..299) { "Supabase scan upload failed (HTTP ${connection.responseCode}); check sanad-scans storage policies" }
            connection.inputStream.close()
        } finally { connection.disconnect() }
    }
    companion object {
        val CHILDREN=setOf("MotherHistoryPregnancyAnomaly","MotherHistoryDelivery","PregnancyVisit")
        val TABLES=setOf("Patient","Record","RecordDetails","MotherHistory","Pregnancy","Delivery","MotherEarlyPP","NeonateEarlyPN","MotherLatePP","NeonateLatePN")+CHILDREN
        fun encode(value: String): String = URLEncoder.encode(value,"UTF-8").replace("+","%20")
    }
}
