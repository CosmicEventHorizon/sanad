package com.sanad.app.application.services
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.*
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test
import com.sanad.app.domain.service.IRecordImageStore
class RecordServiceTest {
    @Test fun originalRecognitionSnapshotSurvivesNormalizationEditsSavingAndReview() = runTest {
        val original=listOf(RecognizedField("weight_g","2.6 kg",.8f," 2.6 kg "),RecognizedField("consultation_date","24/05",.8f,"24/05"))
        val raw=com.sanad.app.infrastructure.ocr.RawRecordData.fromFields("NeonateEarlyPN",original)
        val form=ProcessedForm("NeonateEarlyPN","content://scan",original,recordData=raw)
        val draft=RecordDraft.from(form).copy(sourceImageUri=null,formFields=RecordDraft.from(form).formFields+("weight_g" to "3100"))
        val records=FakeRecords();val service=RecordService(records,PatientService(FakePatients()))
        val id=service.saveVerified(draft.copy(cin="AB12"))
        assertEquals(raw,records.saved!!.record.recordData)
        assertEquals("3100",records.saved!!.fields["weight_g"])
        service.markFieldSeen(id,"consultation_date")
        assertTrue(service.get(id)!!.reviewStatus)
        assertEquals(raw,service.get(id)!!.record.recordData)
        val payload=com.sanad.app.infrastructure.sync.SupabasePayload.rows(service.get(id)!!)
        assertEquals(raw,payload.getValue("Record").single().getString("record_data"))
        assertEquals(" 2.6 kg ",org.json.JSONObject(raw).getJSONObject("fields").getJSONObject("weight_g").getString("raw_value"))
    }
    @Test fun partialDatesSaveWithoutInventingYearsAndRemainReadable() = runTest {
        val records=FakeRecords();val images=FakeImages();val service=RecordService(records,PatientService(FakePatients()),images)
        val draft=RecordDraft(cin="AB12",formType="NeonateEarlyPN",sourceImageUri="content://camera/one",
            formFields=mapOf("consultation_date" to "24/05","weight_g" to "2.6 kg"))
        val id=service.saveVerified(draft)
        assertEquals("",records.saved?.fields?.get("consultation_date"))
        assertEquals("24/05",service.get(id)?.displayFields?.get("consultation_date"))
        assertFalse(records.saved!!.reviewStatus);assertEquals(listOf("content://camera/one"),images.sources)
        service.saveVerified(draft.copy(formFields=draft.formFields+("consultation_date" to "24/05/2026")))
        assertEquals("2026-05-24",records.saved?.fields?.get("consultation_date"))
        assertEquals("2600",records.saved?.fields?.get("weight_g"))
    }
    @Test fun malformedNumbersSaveSeparatelyFromTypedColumnsAndOutliersRemainSaveable() = runTest {
        val records=FakeRecords();val service=RecordService(records,PatientService(FakePatients()))
        val key="PregnancyVisit[0].platelets_per_ul"
        val id=service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "2Z0")))
        assertEquals("",records.saved?.fields?.get(key))
        assertEquals("2Z0",service.get(id)?.displayFields?.get(key));assertFalse(records.saved!!.reviewStatus)
        service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "270")))
        assertEquals("270",records.saved?.fields?.get(key))
        service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "270 ×10^9/L")))
        assertEquals("270000",records.saved?.fields?.get(key))
    }
    @Test fun seeingAllFlaggedFieldsReviewsRecordEvenIfValueRemainsUnusual() = runTest {
        val records=FakeRecords();val store=com.sanad.app.domain.service.MemoryRecordReviewStore()
        val service=RecordService(records,PatientService(FakePatients()),reviews=store)
        val fields=mapOf("consultation_date" to "24/05","weight_g" to "99999999")
        val id=service.saveVerified(RecordDraft(cin="AB12",formType="NeonateEarlyPN",formFields=fields))
        assertFalse(service.get(id)!!.reviewStatus)
        service.markFieldSeen(id,"consultation_date");assertFalse(service.get(id)!!.reviewStatus)
        service.markFieldSeen(id,"weight_g");assertTrue(service.get(id)!!.reviewStatus)
        assertEquals("24/05",service.get(id)!!.displayFields["consultation_date"])
        assertEquals("99999999",service.get(id)!!.fields["weight_g"])
        val reopened=RecordService(records,PatientService(FakePatients()),reviews=store)
        assertTrue(reopened.get(id)!!.reviewStatus)
        assertEquals(setOf("consultation_date","weight_g"),reopened.get(id)!!.review!!.seenKeys)
    }
    @Test fun fieldsSeenBeforeSavingProduceReviewedRecordWithoutCorrections() = runTest {
        val records=FakeRecords();val service=RecordService(records,PatientService(FakePatients()))
        val id=service.saveVerified(RecordDraft(cin="AB12",formType="NeonateEarlyPN",
            formFields=mapOf("consultation_date" to "24/05"),seenFieldKeys=setOf("consultation_date")))
        assertTrue(records.saved!!.reviewStatus)
        assertEquals("24/05",service.get(id)!!.displayFields["consultation_date"])
    }
    @Test fun openingAnUnrelatedFieldDoesNotReviewHiddenWarnings() = runTest {
        val records=FakeRecords();val service=RecordService(records,PatientService(FakePatients()))
        val id=service.saveVerified(RecordDraft(cin="AB12",formType="NeonateEarlyPN",formFields=mapOf("consultation_date" to "24/05")))
        service.markFieldSeen(id,"weight_g")
        assertFalse(service.get(id)!!.reviewStatus)
        assertTrue(service.get(id)!!.review!!.seenKeys.isEmpty())
    }
    @Test fun persistedSeenProgressRepairsInterruptedDatabaseFlagUpdate() = runTest {
        val records=FakeRecords();val store=com.sanad.app.domain.service.MemoryRecordReviewStore()
        val service=RecordService(records,PatientService(FakePatients()),reviews=store)
        val id=service.saveVerified(RecordDraft(cin="AB12",formType="NeonateEarlyPN",formFields=mapOf("consultation_date" to "24/05")))
        val pending=store.read(id)!!
        store.write(id,pending.copy(seenKeys=pending.requiredKeys))
        assertFalse(records.saved!!.reviewStatus)
        assertTrue(service.get(id)!!.reviewStatus)
        assertTrue(records.saved!!.reviewStatus)
    }
    @Test fun reviewCommitsPatientRecordAndFieldsTogether() = runTest {
        val patients=FakePatients();val records=FakeRecords();val service=RecordService(records,PatientService(patients))
        val id=service.saveVerified(RecordDraft(cin=" AB12 ",firstName=" Amina ",lastName=" Diallo ",formType="MotherHistory",formFields=mapOf("cin" to "")))
        val saved=checkNotNull(records.saved)
        assertEquals(id,saved.id);assertEquals("AB12",saved.patient.cin);assertEquals("Amina Diallo",saved.patientName)
        assertTrue(saved.reviewStatus);assertEquals("MotherHistory",saved.formType);assertEquals("AB12",saved.fields["cin"])
    }
    @Test fun originalImageReferencesAreSavedAndCleanedUpOnFailedTransaction() = runTest {
        val records=FakeRecords();val images=FakeImages()
        RecordService(records,PatientService(FakePatients()),images).saveVerified(RecordDraft(cin="AB12",sourceImageUri="content://camera/one",additionalImageUris=listOf("content://camera/two")))
        assertEquals(listOf("content://camera/one","content://camera/two"),images.sources)
        assertEquals(listOf("scans/one.jpg","scans/two.jpg"),records.saved?.recordImages)
        val failing=FakeRecords().apply { fail=true };val rejected=FakeImages()
        try { RecordService(failing,PatientService(FakePatients()),rejected).saveVerified(RecordDraft(cin="AB12",sourceImageUri="content://camera/one"));fail("Save should fail") } catch(_: IllegalStateException) { }
        assertEquals(listOf("scans/one.jpg","scans/two.jpg"),rejected.removed)
    }
    @Test fun existingPatientIsReusedWithoutErasingNames() = runTest {
        val patients=FakePatients().apply { saved=Patient("patient-1","AB12","Amina","Diallo") };val records=FakeRecords()
        RecordService(records,PatientService(patients)).saveVerified(RecordDraft(cin="AB12"))
        assertEquals("patient-1",records.saved?.patientId);assertEquals("Amina Diallo",records.saved?.patientName)
    }
    @Test fun explicitSavedPatientIdWinsWhenOldProfilesShareACin() = runTest {
        val first=Patient("first","AB12","First")
        val selected=Patient("selected","AB12","Selected")
        val patients=object:IPatientRepository {
            override suspend fun save(patient:Patient) { }
            override suspend fun findById(id:String)=listOf(first,selected).firstOrNull { it.id==id }
            override suspend fun findByCin(cin:String)=first
            override fun observeAll():Flow<List<Patient>> = flowOf(listOf(first,selected))
        }
        val records=FakeRecords()
        RecordService(records,PatientService(patients)).saveVerified(RecordDraft(cin="AB12",selectedPatientId="selected"))
        assertEquals("selected",records.saved?.patientId)
    }
    @Test(expected=IllegalArgumentException::class) fun cinIsRequired() = runTest { RecordService(FakeRecords(),PatientService(FakePatients())).saveVerified(RecordDraft()) }
    @Test(expected=IllegalArgumentException::class) fun conflictingCinIsRejected() = runTest {
        RecordService(FakeRecords(),PatientService(FakePatients())).saveVerified(RecordDraft(cin="AB12",formType="MotherHistory",formFields=mapOf("cin" to "XX99")))
    }
}
private class FakePatients: IPatientRepository {
 var saved: Patient?=null
 override suspend fun save(patient:Patient) { saved=patient }
 override suspend fun findById(id:String)=saved?.takeIf { it.id==id }
 override suspend fun findByCin(cin:String)=saved?.takeIf { it.cin==cin }
 override fun observeAll():Flow<List<Patient>> = flowOf(listOfNotNull(saved))
}
private class FakeRecords: IRecordRepository {
 var saved:RecordWithForm?=null
 var fail=false
 override suspend fun save(patient:Patient,record:Record,fields:Map<String,String>) { check(!fail);saved=RecordWithForm(record,patient,fields) }
 override suspend fun findById(id:String)=saved?.takeIf { it.id==id }
 override fun observeAll():Flow<List<RecordWithForm>> = flowOf(listOfNotNull(saved))
 override fun search(query:String)=observeAll()
}

private class FakeImages: IRecordImageStore {
 var sources=emptyList<String>();var removed=emptyList<String>()
 override suspend fun save(recordId:String,sourceUris:List<String>):List<String> { sources=sourceUris;return listOf("scans/one.jpg","scans/two.jpg") }
 override suspend fun remove(references:List<String>) { removed=references }
}
