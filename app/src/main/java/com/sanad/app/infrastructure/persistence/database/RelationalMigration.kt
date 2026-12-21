package com.sanad.app.infrastructure.persistence.database

import android.content.Context
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import com.sanad.app.domain.schema.FormType
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import com.sanad.runtime.OtaAssets
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.UUID
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlinx.coroutines.runBlocking

/** Preserves all old bytes privately before replacing the denormalized schema. */
class RelationalMigration(private val context: Context, from: Int) : Migration(from, 4) {
    override fun migrate(db: SupportSQLiteDatabase) {
        fun read(table: String): List<JSONObject> = db.query("SELECT * FROM `$table`").use { cursor ->
            buildList { while(cursor.moveToNext()) add(JSONObject().apply {
                cursor.columnNames.forEachIndexed { i,key -> put(key,if(cursor.isNull(i)) JSONObject.NULL else cursor.getString(i)) }
            }) }
        }
        val patients = read("patients")
        val records = read("medical_records")
        val archive = JSONObject().put("source_version",startVersion).put("patients",JSONArray(patients)).put("medical_records",JSONArray(records))
        val directory = File(context.filesDir,"migration-archives").apply { mkdirs() }
        val file = File(directory,"room-v$startVersion-${System.currentTimeMillis()}.json")
        val temporary = File(directory,file.name + ".tmp")
        FileOutputStream(temporary).use { it.write(archive.toString().toByteArray(Charsets.UTF_8)); it.fd.sync() }
        check(temporary.renameTo(file)) { "Could not preserve the original records; migration stopped" }
        val schema = OtaAssets(context).open("models/database_schema.json").bufferedReader().use { JSONObject(it.readText()) }
        val definitions = schema.getJSONObject("tables")
        val children = schema.getJSONObject("children")
        val byPatient = patients.associateBy { it.getString("id") }
        fun raw(row: JSONObject): Map<String,String> = runCatching {
            val data = JSONObject(row.optString("formDataJson","{}")); data.keys().asSequence().associateWith { data.optString(it) }
        }.getOrDefault(emptyMap())
        val cinsByPatient = records.mapNotNull { r -> raw(r)["cin"]?.trim()?.takeIf(String::isNotEmpty)?.let { r.optString("patientId") to it } }.groupBy({ it.first }, { it.second }).mapValues { it.value.toSet() }
        db.execSQL("DROP TABLE medical_records"); db.execSQL("DROP TABLE patients")
        SchemaSql.create(db)
        val skipped = JSONArray(); val fieldIssues = JSONArray(); var imported = 0
        fun insert(table: String, values: Map<String,Any?>) {
            val columns = values.keys.joinToString(",") { "`$it`" }
            db.execSQL("INSERT OR REPLACE INTO `$table` ($columns) VALUES (${values.keys.joinToString(",") { "?" }})",values.values.toTypedArray())
        }
        fun typed(table: String, input: Map<String,String>, id: String, record: String?, prefix: String = ""): Map<String,Any?> {
            val values = FieldValues(input); val columns = definitions.getJSONArray(table)
            return (0 until columns.length()).associate { i ->
                val f=columns.getJSONObject(i);val name=f.getString("name");val key=prefix+name
                val result: Any? = when(name) {
                    "id" -> id
                    "record_id" -> record
                    else -> runCatching {
                        when(f.getString("type")) {
                            "DATE" -> values.date(key)
                            "REAL" -> values.decimal(key)
                            "INTEGER", "TIMESTAMP" -> values.integer(key)
                            "BOOLEAN" -> values.boolean(key)?.let { if(it) 1L else 0L }
                            "ENUM" -> values.text(key)?.let { raw ->
                                val choices=f.getJSONArray("values"); (0 until choices.length()).map { choices.getString(it) }.firstOrNull { it.equals(raw,true) } ?: error("Invalid enum")
                            }
                            else -> values.text(key)
                        }
                    }.getOrElse {
                        fieldIssues.put(JSONObject().put("record",record).put("field",key).put("reason","Invalid legacy value; retained in archive")); null
                    }
                }
                require(result!=null || !f.getBoolean("required")) { "Missing required $table.$name" }
                name to result
            }
        }
        for (row in records) {
            val id=row.getString("id"); val oldPatientId=row.optString("patientId")
            // A legacy identifier may have been reused. Never choose between conflicting CINs.
            val candidates=cinsByPatient[oldPatientId].orEmpty()
            val cin=candidates.singleOrNull().orEmpty()
            val type=LegacyFields.form(row.optString("formType"))
            // TODO(legacy-recovery): rows lacking a real CIN/known form are preserved
            // in the private archive. Add a human-assisted import flow later; never
            // invent a CIN, silently delete their evidence, or weaken NOT NULL.
            if(cin.isBlank() || type==null || oldPatientId.isBlank()) {
                skipped.put(JSONObject().put("id",id).put("reason",if(candidates.size>1) "Conflicting CINs require review" else if(cin.isBlank()) "CIN required" else if(oldPatientId.isBlank()) "Patient identity required" else "Unknown form type")); continue
            }
            db.execSQL("SAVEPOINT migrate_record")
            try {
                val oldPatient=byPatient[oldPatientId]
                val patientId=oldPatientId.ifBlank { UUID.randomUUID().toString() }
                val dob=runCatching { FieldValues(mapOf("dob" to oldPatient?.optString("dateOfBirth").orEmpty())).date("dob") }.getOrNull()
                val exists = db.query("SELECT id FROM Patient WHERE id = ?", arrayOf(patientId)).use { it.moveToFirst() }
                if (!exists) insert("Patient",mapOf("id" to patientId,"cin" to cin,"first_name" to null,"last_name" to null,"date_of_birth" to dob))
                insert("Record",mapOf("id" to id,"patient_id" to patientId,"form_type" to type.name,"created_at" to row.optLong("createdAt",0),"review_status" to 0L,"record_images" to runCatching {
                    val source=row.optString("sourceImageUri").takeIf(String::isNotBlank)
                    source?.let { RecordImagesConverter().encode(runBlocking { AndroidRecordImageStore(context).save(id,listOf(it)) }) }
                }.getOrNull()))
                val fields=LegacyFields.convert(type,raw(row)).toMutableMap()
                if(type==FormType.MotherHistory) fields["cin"]=cin
                val nameKey=if(type==FormType.RecordDetails) "parturient_name" else if(type==FormType.Delivery) "patient_name" else null
                nameKey?.let { if(fields[it].isNullOrBlank()) fields[it]=row.optString("patientName") }
                insert(type.name,typed(type.name,fields,UUID.randomUUID().toString(),id))
                for(child in children.keys()) {
                    val info=children.getJSONObject(child)
                    if(info.getString("parent")!=type.name) continue
                    for(index in 0 until info.getInt("maximum_rows")) {
                        val prefix="$child[$index]."; val key=info.getString("key")
                        if(fields.none { (k,v) -> k.startsWith(prefix) && k.substringAfterLast('.')!=key && v.isNotBlank() }) continue
                        val data=fields.toMutableMap()
                        data[prefix+key]=if(key=="anomaly_type") listOf("MISCARRIAGE","PRETERM_DELIVERY","INTRAUTERINE_FETAL_DEATH","OTHER")[index] else (index+1).toString()
                        insert(child,typed(child,data,UUID.randomUUID().toString(),id,prefix))
                    }
                }
                db.execSQL("RELEASE migrate_record"); imported++
            } catch(failure: Exception) {
                db.execSQL("ROLLBACK TO migrate_record"); db.execSQL("RELEASE migrate_record")
                skipped.put(JSONObject().put("id",id).put("reason",failure.message))
            }
        }
        File(directory,file.nameWithoutExtension + "-report.json").writeText(JSONObject().put("imported",imported).put("skipped",skipped).put("field_issues",fieldIssues).toString(2))
    }
}
