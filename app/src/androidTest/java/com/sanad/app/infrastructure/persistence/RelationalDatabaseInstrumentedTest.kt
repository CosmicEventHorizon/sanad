package com.sanad.app.infrastructure.persistence

import android.database.sqlite.SQLiteDatabase
import androidx.room.Room
import androidx.sqlite.db.SupportSQLiteDatabase
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.model.Record
import com.sanad.app.domain.schema.FormType
import com.sanad.app.infrastructure.persistence.database.*
import com.sanad.app.infrastructure.persistence.repository.*
import com.sanad.app.infrastructure.ocr.OnDeviceFormClassificationService
import com.sanad.app.infrastructure.assets.AndroidFormAssetCatalog
import com.sanad.runtime.OtaAssets
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class RelationalDatabaseInstrumentedTest {
    private val context get() = InstrumentationRegistry.getInstrumentation().targetContext
    private fun fresh() = Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java)
        .addCallback(object: androidx.room.RoomDatabase.Callback() { override fun onCreate(db: SupportSQLiteDatabase) { SchemaSql.installChecks(db) } }).build()
    @Test fun allThirteenTablesRoundTripEveryApprovedColumn() = runBlocking {
        val schema=OtaAssets(context).open("models/database_schema.json").bufferedReader().use { JSONObject(it.readText()) }
        val tables=schema.getJSONObject("tables");val children=schema.getJSONObject("children")
        val db=fresh()
        try {
            val repository=RecordRepository(db)
            for((index,type) in FormType.entries.withIndex()) {
                fun sample(f:JSONObject):String = when(f.getString("type")) {
                    "DATE" -> "2026-12-20"; "REAL" -> "2.5"; "INTEGER" -> "12"; "BOOLEAN" -> "true"
                    "ENUM" -> f.getJSONArray("values").getString(0); else -> "test value"
                }
                val fields=linkedMapOf<String,String>()
                val parent=tables.getJSONArray(type.name)
                for(i in 0 until parent.length()) { val f=parent.getJSONObject(i);val n=f.getString("name");if(n !in listOf("id","record_id"))fields[n]=sample(f) }
                for(child in children.keys()) {
                    val info=children.getJSONObject(child);if(info.getString("parent")!=type.name)continue
                    val fs=tables.getJSONArray(child)
                    for(row in 0 until info.getInt("maximum_rows")) for(i in 0 until fs.length()) {
                        val f=fs.getJSONObject(i);val n=f.getString("name");if(n in listOf("id","record_id"))continue
                        fields["$child[$row].$n"]=if(n==info.getString("key")) { if(n=="anomaly_type") f.getJSONArray("values").getString(row) else (row+1).toString() } else sample(f)
                    }
                }
                val patient=Patient("p-$index","CIN-$index","Amina","Test")
                if(type==FormType.MotherHistory)fields["cin"]=patient.cin
                val record=Record("r-$index",patient.id,type,reviewStatus=true)
                repository.save(patient,record,fields)
                val saved=checkNotNull(repository.findById(record.id))
                assertEquals(fields,saved.fields);assertTrue(saved.reviewStatus)
                assertEquals(type.name,saved.formType)
            }
            // Independent positive choices survive together; no exclusive enum collapse.
            val delivery=checkNotNull(repository.findById("r-3"))
            assertEquals("true",delivery.fields["instruments_forceps"]);assertEquals("true",delivery.fields["instruments_vacuum"])
            val mother=checkNotNull(repository.findById("r-4"))
            assertEquals("true",mother.fields["breast_conditions_lymphangitis"]);assertEquals("true",mother.fields["breast_conditions_mastitis_or_abscess"])
            val cursor=db.openHelper.writableDatabase.query("SELECT name FROM sqlite_master WHERE type='table'")
            val names=cursor.use { buildSet { while(it.moveToNext())add(it.getString(0)) } }
            assertTrue(tables.keys().asSequence().all { it in names });assertFalse("medical_records" in names)
            assertEquals(0,db.openHelper.writableDatabase.query("PRAGMA foreign_key_check").use { it.count })
        } finally { db.close() }
    }
    @Test fun badValuesAndForeignKeysAreRejectedAndSaveRollsBack() = runBlocking {
        val db=fresh()
        try {
            val repository=RecordRepository(db)
            try { repository.save(Patient("p","CIN"),Record("r","p",FormType.RecordDetails),mapOf("high_risk_pregnancy" to "not a checkbox"));fail("Invalid value accepted") } catch(_: IllegalArgumentException) { }
            assertNull(db.schemaDao().getRecord("r"));assertNull(db.schemaDao().getPatient("p"))
            val sql=db.openHelper.writableDatabase
            fun reject(query:String) { try { sql.execSQL(query);fail("Constraint not enforced") } catch(_: android.database.SQLException) { } }
            reject("INSERT INTO Patient(id,cin) VALUES ('null-cin',NULL)")
            reject("INSERT INTO Patient(id,cin) VALUES ('empty-cin','')")
            reject("INSERT INTO `Record`(id,patient_id,form_type,created_at,review_status) VALUES ('orphan','missing','Delivery',0,0)")
            sql.execSQL("INSERT INTO Patient(id,cin) VALUES ('valid','AB12')")
            sql.execSQL("INSERT INTO `Record`(id,patient_id,form_type,created_at,review_status) VALUES ('valid-record','valid','RecordDetails',0,0)")
            reject("INSERT INTO Delivery(id,record_id) VALUES ('wrong-type','valid-record')")
            reject("INSERT INTO `Record`(id,patient_id,form_type,created_at,review_status) VALUES ('bad-enum','valid','old_form_name',0,0)")
        } finally { db.close() }
    }
    @Test fun versionTwoMigrationPreservesArchivesAndImportsOnlyIdentifiedPatients() = runBlocking {
        val name="schema-migration-instrumented.db";context.deleteDatabase(name)
        val path=context.getDatabasePath(name);path.parentFile!!.mkdirs()
        SQLiteDatabase.openOrCreateDatabase(path,null).use { sql ->
            sql.execSQL("CREATE TABLE patients(id TEXT PRIMARY KEY,fullName TEXT,dateOfBirth TEXT,phone TEXT,village TEXT,createdAt INTEGER)")
            sql.execSQL("CREATE TABLE medical_records(id TEXT PRIMARY KEY,patientId TEXT,patientName TEXT,visitDate TEXT,gestationalAgeWeeks TEXT,bloodPressure TEXT,weightKg TEXT,notes TEXT,formType TEXT,formDataJson TEXT,sourceImageUri TEXT,createdAt INTEGER,syncStatus TEXT)")
            sql.execSQL("INSERT INTO patients VALUES ('identified','Legacy name','1996-08-14','','',0),('needs-cin','Unidentified','','','',0),('ambiguous','Reused identifier','','','',0)")
            for((id,patient,form,data) in listOf(
                listOf("history","identified","identification_and_history","{\"cin\":\"AB123\",\"age_years\":\"30\"}"),
                listOf("delivery","identified","labor_and_delivery","{\"instrument\":\"FORCEPS\"}"),
                listOf("archived","needs-cin","pregnancy_monitoring","{\"form_number\":\"NOT-A-CIN\"}"),
                listOf("conflict-a","ambiguous","identification_and_history","{\"cin\":\"AA111\"}"),
                listOf("conflict-b","ambiguous","identification_and_history","{\"cin\":\"BB222\"}"))) {
                sql.execSQL("INSERT INTO medical_records VALUES (?,?,?,'','','','','',?,?,'file://original.jpg',0,'PENDING')",arrayOf(id,patient,"Legacy patient",form,data))
            }
            sql.version=2
        }
        val db=Room.databaseBuilder(context,SanadDatabase::class.java,name).addMigrations(RelationalMigration(context,2),RecordDataMigration()).build()
        try {
            val dao=db.schemaDao();assertEquals("AB123",dao.getPatient("identified")?.cin)
            assertNotNull(dao.getMotherHistory("history"));assertNotNull(dao.getDelivery("delivery"));assertNull(dao.getRecord("archived"))
            assertNull(dao.getPatient("ambiguous"));assertNull(dao.getRecord("conflict-a"));assertNull(dao.getRecord("conflict-b"))
            assertFalse(checkNotNull(dao.getRecord("history")).review_status)
            val archives=File(context.filesDir,"migration-archives").listFiles().orEmpty().filter { it.name.endsWith(".json") && !it.name.endsWith("-report.json") }
            assertTrue(archives.any { file ->
                val original=JSONObject(file.readText()).getJSONArray("medical_records")
                (0 until original.length()).any { i -> val row=original.getJSONObject(i);row.optString("sourceImageUri")=="file://original.jpg" && row.optString("formDataJson").contains("NOT-A-CIN") }
            })
        } finally { db.close();context.deleteDatabase(name) }
    }
    @Test fun existingClassifierWeightsRouteAllEightCanonicalForms() = runBlocking {
        val instrumentation=InstrumentationRegistry.getInstrumentation();val assets=instrumentation.context.assets
        assertEquals(FormType.entries.map { it.name }.toSet(),AndroidFormAssetCatalog(OtaAssets(context)).getAvailableForms().map { it.formId }.toSet())
        val samples=assets.open("dayone/examples.json").bufferedReader().use { org.json.JSONArray(it.readText()) }
        for(i in 0 until samples.length()) {
            val sample=samples.getJSONObject(i);val image=File(context.cacheDir,sample.getString("image"))
            assets.open("dayone/"+sample.getString("image")).use { input -> image.outputStream().use { input.copyTo(it) } }
            assertEquals(sample.getString("form_id"),OnDeviceFormClassificationService(context).classify(android.net.Uri.fromFile(image).toString()))
            image.delete()
        }
    }
}
