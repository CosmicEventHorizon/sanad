package com.sanad.host

import android.graphics.Bitmap
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.util.UUID

/** Exercises the actual Android HTTP adapter. Uses synthetic data and removes it. */
class CandidateCloudInstrumentedTest {
    private fun client(): Any {
        val i=InstrumentationRegistry.getInstrumentation();val args=InstrumentationRegistry.getArguments()
        val (context,store)=CandidateOtaValidation.prepare(i.targetContext,checkNotNull(args.getString("candidate")),
            checkNotNull(args.getString("certificate_sha256")),isolatedData=true)
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        val config=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.sync.SupabaseConfig")
        val companion=config.getField("Companion").get(null)
        val defaults=companion.javaClass.getMethod("getDEFAULT").invoke(companion)
        return loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.sync.SupabaseClient")
            .getConstructor(config).newInstance(defaults)
    }
    private fun request(client:Any,method:String,path:String,body:JSONObject?=null):ByteArray =
        client.javaClass.getMethod("request",String::class.java,String::class.java,ByteArray::class.java,String::class.java,Map::class.java)
            .invoke(client,method,path,body?.toString()?.toByteArray(),"application/json",emptyMap<String,String>()) as ByteArray
    private fun upsert(client:Any,table:String,row:JSONObject,conflict:String="id") {
        client.javaClass.getMethod("upsert",String::class.java,JSONObject::class.java,String::class.java)
            .invoke(client,table,row,conflict)
    }
    @Test fun databaseConnectionWorksFromPhone() {
        client().let { it.javaClass.getMethod("checkConnection").invoke(it) }
    }
    @Test fun allFormTablesAndPrivateScanRoundTrip() {
        val client=client();val token=UUID.randomUUID().toString()
        val patient="release-validation-$token";val cin="UI2-CLOUD-$token"
        val forms=listOf("RecordDetails","MotherHistory","Pregnancy","Delivery","MotherEarlyPP","NeonateEarlyPN","MotherLatePP","NeonateLatePN")
        val scan="release-validation/$token/scan.png"
        val file=File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir,"cloud-test-$token.png")
        val bitmap=Bitmap.createBitmap(32,32,Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(android.graphics.Color.WHITE)
        file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) };bitmap.recycle()
        try {
            upsert(client,"Patient",JSONObject().put("id",patient).put("cin",cin).put("first_name","Release test"))
            for(form in forms) {
                val record="$patient-$form"
                val snapshot=JSONObject().put("schema_version",1).put("form_type",form)
                    .put("raw_text"," 2Z0\nعائشة ").toString()
                upsert(client,"Record",JSONObject().put("id",record).put("patient_id",patient).put("form_type",form)
                    .put("created_at","2026-12-25T00:00:00").put("review_status",false).put("record_data",snapshot))
                val row=JSONObject().put("id",record).put("record_id",record)
                if(form=="MotherHistory")row.put("cin",cin)
                upsert(client,form,row,"record_id")
                val result=JSONArray(String(request(client,"GET","/rest/v1/$form?id=eq.$record&select=id,record_id")))
                assertEquals(1,result.length());assertEquals(record,result.getJSONObject(0).getString("record_id"))
                assertFalse(JSONArray(String(request(client,"GET","/rest/v1/Record?id=eq.$record&select=review_status"))).getJSONObject(0).getBoolean("review_status"))
                upsert(client,"Record",JSONObject().put("id",record).put("patient_id",patient).put("form_type",form)
                    .put("created_at","2026-12-25T00:00:00").put("review_status",true).put("record_data",snapshot))
                assertTrue(JSONArray(String(request(client,"GET","/rest/v1/Record?id=eq.$record&select=review_status"))).getJSONObject(0).getBoolean("review_status"))
                val stored=JSONArray(String(request(client,"GET","/rest/v1/Record?id=eq.$record&select=record_data"))).getJSONObject(0)
                assertTrue(stored.get("record_data") is String);assertEquals(snapshot,stored.getString("record_data"))
            }
            client.javaClass.getMethod("uploadScan",String::class.java,File::class.java).invoke(client,scan,file)
            assertArrayEquals(file.readBytes(),request(client,"GET","/storage/v1/object/authenticated/sanad-scans/$scan"))
            // Overwriting the same key must remain safe for synchronization retries.
            client.javaClass.getMethod("uploadScan",String::class.java,File::class.java).invoke(client,scan,file)
        } finally {
            val errors=mutableListOf<Throwable>()
            fun cleanup(action:()->Unit) { runCatching(action).exceptionOrNull()?.let(errors::add) }
            cleanup { request(client,"DELETE","/storage/v1/object/sanad-scans",JSONObject().put("prefixes",JSONArray().put(scan))) }
            for(form in forms)cleanup { request(client,"DELETE","/rest/v1/$form?id=eq.$patient-$form") }
            cleanup { request(client,"DELETE","/rest/v1/Record?patient_id=eq.$patient") }
            cleanup { request(client,"DELETE","/rest/v1/Patient?id=eq.$patient") }
            file.delete()
            check(errors.isEmpty()) { "Synthetic cloud cleanup failed: $errors" }
        }
    }
}
