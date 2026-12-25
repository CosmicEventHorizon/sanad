package com.sanad.app.infrastructure.persistence

import android.database.sqlite.SQLiteDatabase
import android.net.Uri
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.application.services.*
import com.sanad.app.infrastructure.persistence.database.*
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import com.sanad.app.infrastructure.persistence.repository.*
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class RecordImagesInstrumentedTest {
 private val instrumentation get()=InstrumentationRegistry.getInstrumentation()
 private val context get()=instrumentation.targetContext
 private fun image(name:String):File = File(context.cacheDir,name).also { f -> instrumentation.context.assets.open("dayone/RecordDetails.png").use { input -> f.outputStream().use { input.copyTo(it) } } }
 @Test fun savedOriginalsSurviveCacheDeletionAndDatabaseReopening() = runBlocking {
  val name="images-survive.db";context.deleteDatabase(name);val original=image("image-original.png");val extra=image("image-extra.png");val expected=original.readBytes();val store=AndroidRecordImageStore(context)
  var db=Room.databaseBuilder(context,SanadDatabase::class.java,name).build()
  val id=RecordService(RecordRepository(db),PatientService(PatientRepository(db.schemaDao())),store).saveVerified(RecordDraft(cin="IMAGE-TEST",sourceImageUri=Uri.fromFile(original).toString(),additionalImageUris=listOf(Uri.fromFile(extra).toString())))
  original.delete();extra.delete();db.close();db=Room.databaseBuilder(context,SanadDatabase::class.java,name).build()
  try {
   val record=checkNotNull(RecordRepository(db).findById(id));val references=checkNotNull(record.recordImages);assertEquals(2,references.size)
   references.forEach { reference -> val file=checkNotNull(store.resolve(reference));assertArrayEquals(expected,file.readBytes());val bitmap=checkNotNull(store.preview(reference,480));assertTrue(bitmap.width<=480 && bitmap.height<=480);bitmap.recycle() }
   store.remove(references)
  } finally { db.close();context.deleteDatabase(name) }
 }
 @Test fun failedRecordSaveDoesNotLeaveScanFilesOrPartialRows() = runBlocking {
  val original=image("image-failure.png");val root=File(context.filesDir,"scans");val before=root.walkTopDown().filter { it.isFile }.map { it.path }.toSet()
  val db=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
  try {
   val service=RecordService(RecordRepository(db),PatientService(PatientRepository(db.schemaDao())),AndroidRecordImageStore(context))
   try { service.saveVerified(RecordDraft(cin="IMAGE-FAIL",sourceImageUri=Uri.fromFile(original).toString(),formFields=mapOf("unsupported_field" to "invalid")));fail("Unknown schema field accepted") } catch(_:IllegalArgumentException) { }
   assertEquals(before,root.walkTopDown().filter { it.isFile }.map { it.path }.toSet());assertNull(db.schemaDao().patientByCin("IMAGE-FAIL"))
  } finally { db.close();original.delete() }
 }
 @Test fun versionThreeMigrationRetainsAllTablesAndAppliesNoActionForeignKeys() = runBlocking {
  val name="schema3-images-migration.db";context.deleteDatabase(name);val path=context.getDatabasePath(name);path.parentFile!!.mkdirs()
  val schema=instrumentation.context.assets.open("schema/room-v3.json").bufferedReader().use { JSONObject(it.readText()).getJSONObject("database") };val entities=schema.getJSONArray("entities")
  SQLiteDatabase.openOrCreateDatabase(path,null).use { sql ->
   sql.setForeignKeyConstraintsEnabled(true)
   for(i in 0 until entities.length()) { val e=entities.getJSONObject(i);val table=e.getString("tableName");sql.execSQL(e.getString("createSql").replace("\${TABLE_NAME}",table));val indices=e.getJSONArray("indices");for(j in 0 until indices.length())sql.execSQL(indices.getJSONObject(j).getString("createSql").replace("\${TABLE_NAME}",table)) }
   sql.execSQL("INSERT INTO Patient(id,cin) VALUES ('v3-patient','MIGRATION-CIN')")
   for(table in SchemaSql.tableNames.filter { it !in listOf("Patient","Record","MotherHistoryPregnancyAnomaly","MotherHistoryDelivery","PregnancyVisit") }) {
    val id="schema3-$table";sql.execSQL("INSERT INTO `Record`(id,patient_id,form_type,created_at,review_status) VALUES (?,'v3-patient',?,123,1)",arrayOf(id,table))
    if(table=="MotherHistory")sql.execSQL("INSERT INTO MotherHistory(id,record_id,cin) VALUES (?,?,?)",arrayOf(id,id,"MIGRATION-CIN"))
    else sql.execSQL("INSERT INTO `$table`(id,record_id) VALUES (?,?)",arrayOf(id,id))
   }
   sql.execSQL("INSERT INTO MotherHistoryPregnancyAnomaly(id,record_id,anomaly_type,count) VALUES ('a','schema3-MotherHistory','MISCARRIAGE',2)")
   sql.execSQL("INSERT INTO MotherHistoryDelivery(id,record_id,delivery_number,newborn_weight_g) VALUES ('d','schema3-MotherHistory',1,3210)")
   sql.execSQL("INSERT INTO PregnancyVisit(id,record_id,visit_number,weight_kg) VALUES ('v','schema3-Pregnancy',1,55.5)");sql.version=3
  }
  val db=Room.databaseBuilder(context,SanadDatabase::class.java,name).addMigrations(RecordImagesMigration(context),RecordDataMigration()).build()
  try {
   val sql=db.openHelper.writableDatabase
   SchemaSql.tableNames.forEach { table -> assertTrue(sql.query("SELECT COUNT(*) FROM `$table`").use { it.moveToFirst();it.getInt(0)>0 }) }
   assertEquals(8,sql.query("SELECT COUNT(*) FROM `Record`").use { it.moveToFirst();it.getInt(0) });assertNull(db.schemaDao().getRecord("schema3-Delivery")?.record_images)
   assertEquals(55.5,db.schemaDao().getPregnancyVisit("schema3-Pregnancy").single().weight_kg!!,0.0)
   assertEquals(0,sql.query("PRAGMA foreign_key_check").use { it.count })
   for(table in SchemaSql.tableNames)sql.query("PRAGMA foreign_key_list(`$table`)").use { c -> while(c.moveToNext())assertEquals("NO ACTION",c.getString(c.getColumnIndexOrThrow("on_delete"))) }
   try { sql.execSQL("DELETE FROM `Record` WHERE id='schema3-Pregnancy'");fail("Parent delete accepted") } catch(_:android.database.SQLException) { }
  } finally { db.close();context.deleteDatabase(name) }
 }
}
