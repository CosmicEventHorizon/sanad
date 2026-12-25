package com.sanad.app.infrastructure.sync

import com.sanad.app.domain.model.*
import com.sanad.app.domain.schema.FormType
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.util.UUID
import java.util.Base64
import java.io.File

class SupabaseSyncTest {
    private fun sample(type: FormType, id: String = "test-record", patient: Patient = Patient("test-patient","TEST_ONLY")): RecordWithForm {
        val fields=when(type) {
            FormType.MotherHistory -> mapOf("cin" to patient.cin,"age_years" to "30","MotherHistoryPregnancyAnomaly[0].count" to "1","MotherHistoryDelivery[0].newborn_weight_g" to "3100")
            FormType.Pregnancy -> mapOf("height_cm" to "160.5","blood_group" to "AB","PregnancyVisit[0].weight_kg" to "63.5","PregnancyVisit[1].systolic_bp_mmhg" to "120")
            FormType.RecordDetails -> mapOf("region" to "SYNTHETIC CONNECTION TEST","health_facility_type" to "csc","high_risk_pregnancy" to "false")
            FormType.Delivery -> mapOf("delivery_date" to "2026-12-21","instruments_forceps" to "true","instruments_vacuum" to "false")
            FormType.MotherEarlyPP,FormType.MotherLatePP -> mapOf("consultation_date" to "2026-12-21","temperature_c" to "36.5","medications_taken" to "false")
            else -> mapOf("consultation_date" to "2026-12-21","age_days" to "10","advice_given" to "true")
        }
        return RecordWithForm(Record(id,patient.id,type,createdAt=1704067200000,reviewStatus=true),patient,fields)
    }
    @Test fun payloadPreservesTypesAndChildTables() {
        val config=SupabaseConfig.fromJson(JSONObject().put("url",SupabaseConfig.DEFAULT.url).put("publishable_key",SupabaseConfig.DEFAULT.publishableKey).toString())
        assertEquals(SupabaseConfig.DEFAULT,config)
        assertFalse(config.toString().contains(config.publishableKey))
        val result=SupabasePayload.rows(sample(FormType.Pregnancy))
        assertEquals("2024-01-01T00:00:00",result.getValue("Record").single().getString("created_at"))
        assertEquals(160.5,result.getValue("Pregnancy").single().getDouble("height_cm"),0.0)
        assertTrue(result.getValue("Pregnancy").single().isNull("rhesus_factor"))
        assertEquals(2,result.getValue("PregnancyVisit").size)
        assertEquals(2,result.getValue("PregnancyVisit")[1].getInt("visit_number"))
        assertEquals(120,result.getValue("PregnancyVisit")[1].getInt("systolic_bp_mmhg"))
        assertFalse(result.getValue("Record").single().has("record_images"))
        val details=SupabasePayload.rows(sample(FormType.RecordDetails)).getValue("RecordDetails").single()
        assertEquals(false,details.getBoolean("high_risk_pregnancy"))
    }
    @Test fun rawUnrepresentableReadingsStayOutOfTypedPayloadAndReviewFlagIsPreserved() {
        val item=sample(FormType.NeonateEarlyPN).let { it.copy(
            record=it.record.copy(reviewStatus=false),fields=it.fields+("consultation_date" to ""),
            review=com.sanad.app.domain.service.RecordReview(mapOf("consultation_date" to "24/05"),setOf("consultation_date"))) }
        val pending=SupabasePayload.rows(item)
        assertTrue(pending.getValue("NeonateEarlyPN").single().isNull("consultation_date"))
        assertFalse(pending.getValue("Record").single().getBoolean("review_status"))
        assertTrue(SupabasePayload.rows(item.copy(record=item.record.copy(reviewStatus=true))).getValue("Record").single().getBoolean("review_status"))
        assertEquals("24/05",item.displayFields["consultation_date"])
    }
    @Test fun liveDatabaseRoundTripAllEightFormsAndAllThirteenTables() {
        assumeTrue("Live project tests are explicitly opt in",System.getenv("SANAD_SUPABASE_LIVE")=="1")
        val client=SupabaseClient(SupabaseConfig.DEFAULT)
        client.checkConnection()
        val prefix="sanad-connection-test-${UUID.randomUUID()}"
        val patient=Patient("$prefix-patient","SYNTHETIC_CONNECTION_TEST",firstName="Synthetic",lastName="Test")
        val items=FormType.entries.mapIndexed { index,type -> sample(type,"$prefix-$index",patient) }
        val service=SupabaseRecordSyncService(client)
        fun rows(table: String, filter: String): JSONArray = JSONArray(String(client.request("GET","/rest/v1/$table?$filter")))
        try {
            for(item in items) {
                service.syncOne(item);service.syncOne(item) // Repeat without duplicate parent/child rows.
                val record=rows("Record","id=eq.${item.id}").getJSONObject(0)
                assertEquals(item.formType,record.getString("form_type"));assertTrue(record.getBoolean("review_status"))
                val form=rows(item.formType,"record_id=eq.${item.id}");assertEquals(1,form.length())
            }
            val pregnancy=items.single { it.formType=="Pregnancy" }
            assertEquals(2,rows("PregnancyVisit","record_id=eq.${pregnancy.id}").length())
            service.syncOne(pregnancy.copy(fields=pregnancy.fields.filterKeys { !it.startsWith("PregnancyVisit[1].") }))
            assertEquals(1,rows("PregnancyVisit","record_id=eq.${pregnancy.id}").length())
            val history=items.single { it.formType=="MotherHistory" }
            for(table in listOf("MotherHistoryPregnancyAnomaly","MotherHistoryDelivery"))assertEquals(1,rows(table,"record_id=eq.${history.id}").length())
            val details=items.single { it.formType=="RecordDetails" }
            assertFalse(rows("RecordDetails","record_id=eq.${details.id}").getJSONObject(0).getBoolean("high_risk_pregnancy"))
        } finally {
            // Delete only IDs minted by this test, children before parents (NO ACTION FKs).
            for(item in items) {
                val tables=when(item.formType) { "MotherHistory"->listOf("MotherHistoryPregnancyAnomaly","MotherHistoryDelivery");"Pregnancy"->listOf("PregnancyVisit");else->emptyList() }
                for(table in tables+item.formType)client.request("DELETE","/rest/v1/$table?record_id=eq.${item.id}")
                client.request("DELETE","/rest/v1/Record?id=eq.${item.id}")
            }
            client.request("DELETE","/rest/v1/Patient?id=eq.${patient.id}")
            assertEquals(0,rows("Patient","id=eq.${patient.id}").length())
        }
    }
    @Test fun livePatientOnlySyncWorksBeforeAnyFormIsCreated() = kotlinx.coroutines.runBlocking {
        assumeTrue("Live project tests are explicitly opt in",System.getenv("SANAD_SUPABASE_LIVE")=="1")
        val client=SupabaseClient(SupabaseConfig.DEFAULT)
        val patient=Patient("sanad-patient-only-test-${UUID.randomUUID()}","SYNTHETIC_PATIENT_ONLY","Synthetic","Test")
        try {
            assertEquals(1,SupabaseRecordSyncService(client).syncPatients(listOf(patient)).getOrThrow())
            val rows=JSONArray(String(client.request("GET","/rest/v1/Patient?id=eq.${patient.id}")))
            assertEquals(1,rows.length());assertEquals(patient.cin,rows.getJSONObject(0).getString("cin"))
        } finally { client.request("DELETE","/rest/v1/Patient?id=eq.${patient.id}") }
    }
    @Test fun livePhotoSyncLinksOnlyUploadedOriginals() {
        assumeTrue("Live project tests are explicitly opt in",System.getenv("SANAD_SUPABASE_LIVE")=="1")
        val client=SupabaseClient(SupabaseConfig.DEFAULT)
        val id="sanad-photo-test-${UUID.randomUUID()}"
        val key="connection-tests/$id.png"
        val bytes=Base64.getDecoder().decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf9kAAAAASUVORK5CYII=")
        val file=File.createTempFile("sanad-scan-test-",".png").apply { writeBytes(bytes) }
        val item=sample(FormType.Delivery,id,Patient("$id-patient","SYNTHETIC_PHOTO_TEST")).let { it.copy(record=it.record.copy(recordImages=listOf(key))) }
        val service=SupabaseRecordSyncService(client) { reference -> file.takeIf { reference==key } }
        try {
            service.syncOne(item)
            service.syncOne(item) // Retry overwrites the same object and record safely.
            val record=JSONArray(String(client.request("GET","/rest/v1/Record?id=eq.$id"))).getJSONObject(0)
            assertEquals(key,record.getJSONArray("record_images").getString(0))
            assertArrayEquals(bytes,client.request("GET","/storage/v1/object/authenticated/sanad-scans/$key"))
        } finally {
            client.request("DELETE","/rest/v1/Delivery?record_id=eq.$id")
            client.request("DELETE","/rest/v1/Record?id=eq.$id")
            client.request("DELETE","/rest/v1/Patient?id=eq.${item.patientId}")
            client.request("DELETE","/storage/v1/object/sanad-scans",JSONObject().put("prefixes",JSONArray(listOf(key))).toString().toByteArray())
            file.delete()
        }
    }
}
