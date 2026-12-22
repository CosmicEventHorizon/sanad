package com.sanad.app.presentation.patients

import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.CompositionLocalProvider
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.viewmodel.compose.LocalViewModelStoreOwner
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.R
import com.sanad.app.SanadNavigation
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.*
import com.sanad.app.domain.service.*
import com.sanad.app.infrastructure.persistence.AndroidPatientSessionStore
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.repository.*
import com.sanad.app.presentation.SanadViewModelFactory
import com.sanad.app.presentation.components.FrenchFormTitles
import com.sanad.app.presentation.theme.SanadTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import java.io.File

class PatientSessionInstrumentedTest {
    @get:Rule val compose=createComposeRule()
    @Test fun navigationKeepsTwoFormsWithPatientAThenClearsForPatientB() = runBlocking {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val db=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
        val patients=PatientService(PatientRepository(db.schemaDao()));val repository=RecordRepository(db)
        val images=object:IRecordImageStore {
            override suspend fun save(recordId:String,sourceUris:List<String>)=emptyList<String>()
            override suspend fun remove(references:List<String>) { }
        }
        val records=RecordService(repository,patients,images)
        val store=AndroidPatientSessionStore(context,"patient-session-ui-test");store.save(null)
        val sessions=PatientSessionService(store);var captures=0;var pipelineCalls=0
        val workflow=ScanWorkflowService(ScanService(
            object:IFormClassificationService { override suspend fun classify(imageUri:String)=if(imageUri.endsWith("2"))"MotherHistory" else "RecordDetails" },
            object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
            object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
            object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String):List<RecognizedField> {
                pipelineCalls++
                return if(formType=="MotherHistory")listOf(RecognizedField("cin","OCR-OTHER-PATIENT",.7f),RecognizedField("age_years","28",.9f))
                else listOf(RecognizedField("form_number","1234",.9f),RecognizedField("region","Test region",.9f))
            } },
        ),sessions)
        val visible=mutableStateOf(true)
        val owner=object:ViewModelStoreOwner { override val viewModelStore=ViewModelStore() }
        compose.setContent { CompositionLocalProvider(LocalViewModelStoreOwner provides owner) { if(visible.value)SanadTheme {
            SanadNavigation(SanadViewModelFactory(workflow,records,sessions,patients),cameraContent={ _,captured ->
                Button(onClick={ captures++;captured("test://session-form-$captures") },modifier=Modifier.testTag("test-capture")) { Text("Capture synthetic form") }
            })
        } } }
        fun enter(cin: String,name: String) {
            android.util.Log.i("PatientFlowTest","Enter $cin")
            compose.onNodeWithTag("patient-entry-cin").performTextReplacement(cin)
            compose.onNodeWithTag("patient-entry-first_name").performTextReplacement(name)
            compose.onNodeWithTag("patient-entry-last_name").performTextReplacement("Test")
            compose.onNodeWithTag("patient-begin").performClick()
            compose.waitUntil(15000) { sessions.active.value!=null }
        }
        fun scan(type: String) {
            android.util.Log.i("PatientFlowTest","Scan $type")
            compose.onNodeWithTag("patient-scan").performClick()
            compose.onNodeWithTag("test-capture").performClick()
            compose.onNodeWithText(FrenchFormTitles.forForm(type)).assertIsDisplayed()
            compose.onNodeWithTag("review-field-cin").assertDoesNotExist()
        }
        fun save(count: Int) {
            android.util.Log.i("PatientFlowTest","Save $count")
            compose.onNodeWithText(context.getString(R.string.save_record)).performClick()
            compose.waitUntil(15000) { sessions.active.value?.forms?.size==count }
            compose.onNodeWithTag("patient-scan").assertIsDisplayed()
        }
        try {
            compose.onNodeWithText(context.getString(R.string.scan_form)).assertDoesNotExist()
            compose.onNodeWithText(context.getString(R.string.upload_image)).assertDoesNotExist()
            compose.onNodeWithTag("last-synced").assertIsDisplayed()
            compose.onNodeWithTag("test-capture").assertDoesNotExist()
            compose.onNodeWithTag("patient-begin").performClick()
            compose.onNodeWithTag("patient-entry-error").assertIsDisplayed();assertEquals(0,pipelineCalls)
            enter("SESSION-A","Amina")
            val ownerA=checkNotNull(sessions.active.value).id
            scan("RecordDetails")
            val screenshot=File(context.getExternalFilesDir("validation"),"french-title-review.png")
            compose.onRoot().captureToImage().asAndroidBitmap().let { bitmap -> screenshot.outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) } }
            save(1)
            scan("MotherHistory")
            compose.onNodeWithText(context.getString(R.string.session_cin_mismatch)).assertExists()
            save(2)
            val firstSession=checkNotNull(sessions.active.value)
            val savedA=firstSession.forms.map { checkNotNull(records.get(it.recordId)) }
            assertTrue(savedA.all { it.patient.cin=="SESSION-A" && it.patient.firstName=="Amina" })
            assertEquals(1,savedA.map { it.patientId }.toSet().size)
            assertEquals("SESSION-A",savedA.single { it.formType=="MotherHistory" }.fields["cin"])
            assertEquals(ownerA,PatientSessionService(store).active.value?.id)
            assertEquals(2,PatientSessionService(store).active.value?.forms?.size)
            compose.onNodeWithContentDescription(context.getString(R.string.back)).performClick()
            assertNull(sessions.active.value);assertNull(store.load())
            compose.onNodeWithTag("patient-entry-cin").assert(SemanticsMatcher.expectValue(androidx.compose.ui.semantics.SemanticsProperties.EditableText,androidx.compose.ui.text.AnnotatedString("")))
            // Saved patients must reopen all historical forms, not just this session's list.
            compose.onNodeWithTag("saved-patients").performClick()
            compose.waitUntil(15000) { compose.onAllNodesWithTag("saved-patient-SESSION-A").fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithTag("saved-patient-SESSION-A").performClick()
            compose.waitUntil(15000) { sessions.active.value!=null }
            assertTrue(sessions.active.value!!.forms.isEmpty())
            val historyTitle=context.getString(R.string.session_saved_forms,2)
            compose.waitUntil(15000) { compose.onAllNodesWithText(historyTitle).fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithText(historyTitle).performScrollTo().assertIsDisplayed()
            compose.onNodeWithContentDescription(context.getString(R.string.back)).performClick()
            enter("SESSION-B","Fatima")
            assertNotEquals(ownerA,sessions.active.value?.id)
            // A new patient is saved even before a first form is scanned.
            compose.onNodeWithContentDescription(context.getString(R.string.back)).performClick()
            compose.onNodeWithTag("saved-patients").performClick()
            compose.waitUntil(15000) { compose.onAllNodesWithTag("saved-patient-SESSION-B").fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithTag("saved-patient-SESSION-B").performClick()
            compose.waitUntil(15000) { sessions.active.value?.patient?.cin=="SESSION-B" }
            scan("RecordDetails");save(1)
            val savedB=checkNotNull(records.get(checkNotNull(sessions.active.value).forms.single().recordId))
            assertEquals("SESSION-B",savedB.patient.cin);assertEquals("Fatima",savedB.patient.firstName)
            assertNotEquals(savedA.first().patientId,savedB.patientId)
            assertTrue(savedA.all { records.get(it.id)?.patient?.cin=="SESSION-A" })
        } catch(error:Throwable) {
            android.util.Log.e("PatientFlowTest","Patient navigation failed",error)
            throw error
        } finally {
            compose.runOnIdle { visible.value=false;owner.viewModelStore.clear() }
            sessions.finish()
            // Cancel view-model collectors before closing their Room connection.
            val drained=java.util.concurrent.CountDownLatch(1)
            db.transactionExecutor.execute { drained.countDown() }
            check(drained.await(15,java.util.concurrent.TimeUnit.SECONDS))
            db.close()
        }
    }
}
