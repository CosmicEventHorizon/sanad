package com.sanad.host

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.runtime.OtaStore
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.suspendCoroutine
import kotlin.coroutines.intrinsics.COROUTINE_SUSPENDED

class RecordDataInstrumentedTest {
    private fun call(target:Any,name:String,vararg args:Any):Any? = runBlocking {
        suspendCoroutine { continuation ->
            try {
                val method=target.javaClass.methods.single { it.name==name && it.parameterCount==args.size+1 }
                val result=method.invoke(target,*args,continuation)
                if(result!==COROUTINE_SUSPENDED)continuation.resume(result)
            } catch(error:Throwable) { continuation.resumeWithException(error.cause ?: error) }
        }
    }
    private fun inventory(db:SQLiteDatabase,tables:List<String>):JSONObject = JSONObject().also { result ->
        for(table in tables) {
            val rows=JSONArray()
            db.rawQuery("SELECT * FROM `$table` ORDER BY id",null).use { cursor ->
                while(cursor.moveToNext())rows.put(JSONObject().apply {
                    cursor.columnNames.forEachIndexed { i,key -> if(key!="record_data")put(key,if(cursor.isNull(i))JSONObject.NULL else cursor.getString(i)) }
                })
            }
            result.put(table,rows)
        }
    }
    @Test fun room4MigrationPreservesAllTablesAndRawSnapshotSurvivesReviewReopenAndPayload() {
        val i=InstrumentationRegistry.getInstrumentation();val args=InstrumentationRegistry.getArguments()
        val (context,store)=CandidateOtaValidation.prepare(i.targetContext,checkNotNull(args.getString("candidate")),
            checkNotNull(args.getString("certificate_sha256")),isolatedData=true)
        val schema=JSONObject(i.context.assets.open("schema/room-v4.json").bufferedReader().use { it.readText() }).getJSONObject("database")
        val entities=schema.getJSONArray("entities")
        val tables=(0 until entities.length()).map { entities.getJSONObject(it).getString("tableName") }
        val path=context.getDatabasePath("sanad.db");path.parentFile!!.mkdirs()
        lateinit var before:JSONObject
        val forms=CandidateFeatureUiInstrumentedTest.forms.keys
        SQLiteDatabase.openOrCreateDatabase(path,null).use { db ->
            for(index in 0 until entities.length()) {
                val entity=entities.getJSONObject(index);val table=entity.getString("tableName")
                db.execSQL(entity.getString("createSql").replace("\${TABLE_NAME}",table))
                val indices=entity.getJSONArray("indices")
                for(n in 0 until indices.length())db.execSQL(indices.getJSONObject(n).getString("createSql").replace("\${TABLE_NAME}",table))
            }
            val setup=schema.getJSONArray("setupQueries")
            for(index in 0 until setup.length())db.execSQL(setup.getString(index))
            db.execSQL("INSERT INTO Patient(id,cin,first_name) VALUES ('old-patient','MIGRATION-RAW','Synthetic')")
            for(form in forms) {
                val id="old-$form"
                db.execSQL("INSERT INTO `Record`(id,patient_id,form_type,created_at,review_status,record_images) VALUES (?,'old-patient',?,1234,1,?)",arrayOf(id,form,"[\"scans/preserved.png\"]"))
                if(form=="MotherHistory")db.execSQL("INSERT INTO MotherHistory(id,record_id,cin) VALUES (?,?,'MIGRATION-RAW')",arrayOf(id,id))
                else db.execSQL("INSERT INTO `$form`(id,record_id) VALUES (?,?)",arrayOf(id,id))
            }
            db.execSQL("INSERT INTO MotherHistoryPregnancyAnomaly(id,record_id,anomaly_type,count) VALUES ('anomaly','old-MotherHistory','MISCARRIAGE',1)")
            db.execSQL("INSERT INTO MotherHistoryDelivery(id,record_id,delivery_number,newborn_weight_g) VALUES ('delivery','old-MotherHistory',1,3100)")
            db.execSQL("INSERT INTO PregnancyVisit(id,record_id,visit_number,weight_kg) VALUES ('visit','old-Pregnancy',1,63.5)")
            db.version=4;before=inventory(db,tables)
        }
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        val type=loaded.context.classLoader.loadClass("com.sanad.app.di.AppContainer")
        var container=type.getConstructor(Context::class.java).newInstance(loaded.context)
        try {
            var service=type.getMethod("getRecordService").invoke(container)
            assertNotNull(call(service,"get","old-RecordDetails"))
            SQLiteDatabase.openDatabase(path.absolutePath,null,SQLiteDatabase.OPEN_READONLY).use { db ->
                assertEquals(5,db.version)
                assertEquals(before.toString(),inventory(db,tables).toString())
                assertEquals(8,db.rawQuery("SELECT COUNT(*) FROM `Record` WHERE record_data = '{}'",null).use { it.moveToFirst();it.getInt(0) })
                assertEquals(0,db.rawQuery("PRAGMA foreign_key_check",null).use { it.count })
            }
            val snapshot=JSONObject().put("schema_version",1).put("form_type","NeonateEarlyPN")
                .put("raw_text"," 2.6 kg\n٢٤/٠٥ ").toString()
            val draftType=loaded.context.classLoader.loadClass("com.sanad.app.application.dto.RecordDraft")
            val empty=draftType.getConstructor().newInstance();val copy=draftType.methods.single { it.name=="copy" }
            val parts=(1..copy.parameterCount).map { draftType.getMethod("component$it").invoke(empty) }.toMutableList()
            parts[0]="MIGRATION-RAW";parts[4]=mapOf("weight_g" to "3100","consultation_date" to "24/05")
            parts[5]="NeonateEarlyPN";parts[parts.lastIndex]=snapshot
            val id=call(service,"saveVerified",copy.invoke(empty,*parts.toTypedArray())) as String
            call(service,"markFieldSeen",id,"consultation_date")
            call(container,"shutdown")
            container=type.getConstructor(Context::class.java).newInstance(loaded.context)
            service=type.getMethod("getRecordService").invoke(container)
            val item=checkNotNull(call(service,"get",id))
            assertTrue(item.javaClass.getMethod("getReviewStatus").invoke(item) as Boolean)
            val record=item.javaClass.getMethod("getRecord").invoke(item)
            assertEquals(snapshot,record.javaClass.getMethod("getRecordData").invoke(record))
            val recordCopy=record.javaClass.methods.single { it.name=="copy" }
            val changed=(1..recordCopy.parameterCount).map { record.javaClass.getMethod("component$it").invoke(record) }.toMutableList()
            changed[changed.lastIndex]="{\"edited\":true}"
            val repository=type.getMethod("getRecordRepository").invoke(container)
            call(repository,"save",item.javaClass.getMethod("getPatient").invoke(item),recordCopy.invoke(record,*changed.toTypedArray()),item.javaClass.getMethod("getFields").invoke(item))
            val persisted=checkNotNull(call(service,"get",id)).let { it.javaClass.getMethod("getRecord").invoke(it) }
            assertEquals(snapshot,persisted.javaClass.getMethod("getRecordData").invoke(persisted))
            val payloadType=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.sync.SupabasePayload")
            val rows=payloadType.getMethod("rows",item.javaClass).invoke(payloadType.getField("INSTANCE").get(null),item) as Map<*,*>
            val row=(rows["Record"] as List<*>).single() as JSONObject
            assertEquals(snapshot,row.getString("record_data"));assertTrue(row.getBoolean("review_status"))
        } finally { call(container,"shutdown") }
    }
}
