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
    @Test fun partialDatesNeverBecomeInventedYearsOrTriggerImageWrites() = runTest {
        val records=FakeRecords();val images=FakeImages();val service=RecordService(records,PatientService(FakePatients()),images)
        val draft=RecordDraft(cin="AB12",formType="NeonateEarlyPN",sourceImageUri="content://camera/one",
            formFields=mapOf("consultation_date" to "24/05","weight_g" to "2.6 kg"))
        try { service.saveVerified(draft);fail("Partial dates need their actual year") }
        catch(e:IllegalArgumentException) { assertTrue(e.message.orEmpty().contains("consultation_date")) }
        assertNull(records.saved);assertTrue(images.sources.isEmpty())
        service.saveVerified(draft.copy(formFields=draft.formFields+("consultation_date" to "24/05/2026")))
        assertEquals("2026-05-24",records.saved?.fields?.get("consultation_date"))
        assertEquals("2600",records.saved?.fields?.get("weight_g"))
    }
    @Test fun malformedNumbersAreRejectedButConfirmedOutliersRemainSaveable() = runTest {
        val records=FakeRecords();val service=RecordService(records,PatientService(FakePatients()))
        val key="PregnancyVisit[0].platelets_per_ul"
        try { service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "2Z0")));fail("Letters must not reach a numeric column") }
        catch(_:IllegalArgumentException) { }
        assertNull(records.saved)
        service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "270")))
        assertEquals("270",records.saved?.fields?.get(key))
        service.saveVerified(RecordDraft(cin="AB12",formType="Pregnancy",formFields=mapOf(key to "270 ×10^9/L")))
        assertEquals("270000",records.saved?.fields?.get(key))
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
