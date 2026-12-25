package com.sanad.app.infrastructure.sync

import com.sanad.app.domain.model.RecordWithForm
import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.schema.SchemaFields
import com.sanad.app.domain.service.IRecordSyncService
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.json.JSONArray
import java.io.File
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** Local Room remains authoritative offline. Upserts are repeatable after interruption. */
class SupabaseRecordSyncService(private val client: SupabaseClient, private val imageFile: (String)->File? = { null }): IRecordSyncService {
    override suspend fun syncPatients(patients: List<Patient>): Result<Int> = withContext(Dispatchers.IO) {
        try { patients.forEach { client.upsert("Patient",SupabasePayload.patient(it)) };Result.success(patients.size) }
        catch(cancelled: CancellationException) { throw cancelled }
        catch(failure: Exception) { Result.failure(failure) }
    }
    override suspend fun sync(records: List<RecordWithForm>): Result<Int> = withContext(Dispatchers.IO) {
        try { records.forEach { syncOne(it) };Result.success(records.size) }
        catch(cancelled: CancellationException) { throw cancelled }
        catch(failure: Exception) { Result.failure(failure) }
    }
    fun syncOne(item: RecordWithForm) {
        val payload=SupabasePayload.rows(item)
        for((table,rows) in payload) for(row in rows) client.upsert(table,row,when(table) {
            "Patient","Record" -> "id"
            "MotherHistoryPregnancyAnomaly" -> "record_id,anomaly_type"
            "MotherHistoryDelivery" -> "record_id,delivery_number"
            "PregnancyVisit" -> "record_id,visit_number"
            else -> "record_id"
        })
        for(table in payload.keys.filter { it in SupabaseClient.CHILDREN }) {
            val discriminator=when(table) { "MotherHistoryPregnancyAnomaly"->"anomaly_type";"MotherHistoryDelivery"->"delivery_number";else->"visit_number" }
            client.deleteChildren(table,item.id,discriminator,payload.getValue(table).map { it.get(discriminator).toString() })
        }
        // Database rows are saved even if Storage RLS refuses images. Never publish dangling
        // image keys; retry the pending record after storage policies are configured.
        item.recordImages?.let { keys ->
            keys.forEach { key -> client.uploadScan(key,checkNotNull(imageFile(key)) { "Saved original is unavailable for upload" }) }
            // Use the same complete-row upsert as database sync. It works on both Android
            // and JVM HTTP clients and satisfies all required Record columns.
            client.upsert("Record",payload.getValue("Record").single().put("record_images",JSONArray(keys)))
        }
    }
}

object SupabasePayload {
    private fun nullable(value: Any?) = value ?: JSONObject.NULL
    fun patient(p: Patient) = JSONObject().put("id",p.id).put("cin",p.cin).put("first_name",nullable(p.firstName)).put("last_name",nullable(p.lastName)).put("date_of_birth",nullable(p.dateOfBirth))
    fun rows(item: RecordWithForm): Map<String,List<JSONObject>> {
        val p=item.patient
        val result=linkedMapOf(
            "Patient" to listOf(patient(p)),
            "Record" to listOf(JSONObject().put("id",item.id).put("patient_id",p.id).put("form_type",item.formType)
                .put("created_at",DateTimeFormatter.ISO_LOCAL_DATE_TIME.format(Instant.ofEpochMilli(item.createdAt).atOffset(ZoneOffset.UTC))).put("review_status",item.reviewStatus)
                .put("record_data",item.record.recordData))
        )
        val types=SchemaFields.types.getValue(item.formType)
        val fields=FieldValues(item.fields)
        fun row(prefix: String, id: String): JSONObject {
            val json=JSONObject().put("id",id).put("record_id",item.id)
            for((key,type) in types) {
                if(prefix.isEmpty() && '.' in key)continue
                if(prefix.isNotEmpty() && !key.startsWith(prefix))continue
                val name=key.removePrefix(prefix)
                val value: Any?=when(type) {
                    "BOOLEAN" -> fields.boolean(key)
                    "INTEGER" -> fields.integer(key)
                    "REAL" -> fields.decimal(key)
                    "DATE" -> fields.date(key)
                    else -> fields.text(key)
                }
                json.put(name,nullable(value))
            }
            return json
        }
        result[item.formType]=listOf(row("",item.id))
        val childTables=when(item.formType) { "MotherHistory" -> listOf("MotherHistoryPregnancyAnomaly","MotherHistoryDelivery");"Pregnancy"->listOf("PregnancyVisit");else->emptyList() }
        for(table in childTables) {
            val count=when(table) { "MotherHistoryPregnancyAnomaly"->4;"MotherHistoryDelivery"->5;else->9 }
            val discriminator=when(table) { "MotherHistoryPregnancyAnomaly"->"anomaly_type";"MotherHistoryDelivery"->"delivery_number";else->"visit_number" }
            result[table]=(0 until count).mapNotNull { index ->
                val prefix="$table[$index]."
                if(item.fields.none { (key,value)->key.startsWith(prefix) && key.removePrefix(prefix)!=discriminator && value.isNotBlank() })null
                else row(prefix,"${item.id}:$table:$index").put(discriminator,if(table=="MotherHistoryPregnancyAnomaly") listOf("MISCARRIAGE","PRETERM_DELIVERY","INTRAUTERINE_FETAL_DEATH","OTHER")[index] else index+1)
            }
        }
        return result
    }
}
