package com.sanad.app.application.services

import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.IPatientSessionStore
import com.sanad.app.domain.service.*
import kotlinx.coroutines.*
import kotlinx.coroutines.test.*
import org.junit.Assert.*
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class PatientSessionServiceTest {
    @Test fun selectedIdentityAndSavedFormsRestoreUntilExplicitFinish() {
        val store=MemorySession();val sessions=PatientSessionService(store)
        val selected=sessions.start(SessionPatient(" A12 "," Amina "," Diallo "))
        assertEquals("A12",selected.patient.cin);assertEquals("Amina Diallo",selected.patient.fullName)
        sessions.recordSaved(selected.id,"r1","RecordDetails");sessions.recordSaved(selected.id,"r1","RecordDetails")
        val restored=PatientSessionService(store)
        assertEquals(1,restored.active.value?.forms?.size)
        assertEquals(selected.id,restored.active.value?.id)
        restored.finish();assertNull(PatientSessionService(store).active.value)
        val next=restored.start(SessionPatient("B34","Fatima","Test"))
        restored.recordSaved(selected.id,"late","Delivery")
        assertNotEquals(selected.id,next.id);assertTrue(restored.active.value!!.forms.isEmpty())
    }
    @Test fun existingProfilesKeepTheirPrimaryKeyWithoutInventingMissingNames() {
        val sessions=PatientSessionService()
        val selected=sessions.selectSaved(Patient("saved-patient","A12"))
        assertEquals("saved-patient",selected.patient.patientId)
        assertTrue(selected.patient.firstName.isEmpty());assertTrue(selected.patient.lastName.isEmpty())
    }
    @Test fun nameAndCinAreRequiredBeforeOpeningASession() {
        for(patient in listOf(SessionPatient("","Amina",""),SessionPatient("A12","",""))) {
            assertTrue(runCatching { PatientSessionService().start(patient) }.isFailure)
        }
    }
    @Test fun scanningWithoutPatientDoesNotInvokePipeline() = runTest {
        var calls=0;val workflow=workflow(PatientSessionService()) { calls++;emptyList() }
        assertTrue(runCatching { workflow.process("test://form") }.isFailure)
        assertEquals(0,calls)
    }
    @Test fun staleResultCannotMoveFromOnePatientToAnother() = runTest {
        val sessions=PatientSessionService();val first=sessions.start(SessionPatient("A12","Amina","Test"))
        val release=CompletableDeferred<Unit>()
        val workflow=workflow(sessions) { release.await();emptyList() }
        val task=async { runCatching { workflow.process("test://old",first.id) } };runCurrent()
        sessions.finish();sessions.start(SessionPatient("B34","Fatima","Test"));release.complete(Unit)
        assertTrue(task.await().isFailure);assertNull(workflow.latestForm.value);assertNull(workflow.latestPatientSession)
    }
    @Test fun newerCaptureWinsEvenWithinTheSamePatientSession() = runTest {
        val sessions=PatientSessionService();val patient=sessions.start(SessionPatient("A12","Amina","Test"))
        val release=CompletableDeferred<Unit>()
        val workflow=workflow(sessions) { uri -> if(uri.endsWith("old"))release.await();emptyList() }
        val old=async { runCatching { workflow.process("test://old",patient.id) } };runCurrent()
        workflow.process("test://new",patient.id);release.complete(Unit)
        assertTrue(old.await().isFailure);assertEquals("test://new",workflow.latestForm.value?.sourceImageUri)
        assertEquals(patient.id,workflow.latestPatientSession?.id)
    }
    private fun workflow(sessions: PatientSessionService, process: suspend (String)->List<RecognizedField>)=ScanWorkflowService(ScanService(
        object:IFormClassificationService { override suspend fun classify(imageUri:String)="Pregnancy" },
        object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
        object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
        object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String)=process(imageUri) },
    ),sessions)
}
private class MemorySession: IPatientSessionStore {
    private var saved: PatientSession?=null
    override fun load()=saved
    override fun save(session: PatientSession?) { saved=session }
}
