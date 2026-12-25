package com.sanad.app.presentation.review

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.*
import com.sanad.app.domain.schema.SchemaFields
import com.sanad.app.domain.service.*
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.repository.*
import com.sanad.app.presentation.theme.SanadTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import java.io.File

class CollapsibleReviewInstrumentedTest {
    @get:Rule val compose=createComposeRule()
    @Test fun visitEditsSurviveCollapsingAndMissingCinReopensPatientBeforeSave() = runBlocking {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val db=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
        val repository=RecordRepository(db)
        val images=object:IRecordImageStore {
            override suspend fun save(recordId: String, sourceUris: List<String>)=emptyList<String>()
            override suspend fun remove(references: List<String>) { }
        }
        val records=RecordService(repository,PatientService(PatientRepository(db.schemaDao())),images)
        val fields=SchemaFields.types.getValue("Pregnancy").keys.map { key ->
            val value=when(key) {
                "PregnancyVisit[0].weight_kg" -> "62.5"
                "PregnancyVisit[1].weight_kg" -> "64"
                else -> if(key.endsWith(".visit_number")) ((Regex("\\[(\\d+)\\]").find(key)!!.groupValues[1].toInt())+1).toString() else ""
            }
            RecognizedField(key,value,if(value.isBlank())0f else .6f)
        }
        val workflow=ScanWorkflowService(ScanService(
            object:IFormClassificationService { override suspend fun classify(imageUri:String)="Pregnancy" },
            object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
            object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
            object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String)=fields },
        ))
        workflow.process("test://accordion-pregnancy")
        val vm=ReviewViewModel(workflow,records)
        val visible=mutableStateOf(true)
        compose.setContent { if(visible.value)SanadTheme { ReviewScreen(vm,onBack={},onSaved={}) } }
        fun scroll(tag: String) { compose.onNodeWithTag("review-list").performScrollToNode(hasTestTag(tag)) }
        try {
            compose.onNodeWithTag("review-field-cin").assertExists()
            scroll("review-group-PregnancyVisit[0]")
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            scroll("review-group-PregnancyVisit[0].exam")
            compose.onNodeWithTag("review-group-PregnancyVisit[0].exam").performClick()
            scroll("review-field-PregnancyVisit[0].weight_kg")
            val labelBounds=compose.onNodeWithTag("review-label-PregnancyVisit[0].weight_kg").fetchSemanticsNode().boundsInRoot
            val inputBounds=compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").fetchSemanticsNode().boundsInRoot
            assertTrue("The label must sit above the input, outside its border",labelBounds.bottom<=inputBounds.top)
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").performTextReplacement("65.5")
            scroll("review-group-PregnancyVisit[1]")
            compose.onNodeWithTag("review-group-PregnancyVisit[1]").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            compose.onNodeWithTag("review-field-PregnancyVisit[1].weight_kg").assertDoesNotExist()
            scroll("review-group-PregnancyVisit[1].exam")
            compose.onNodeWithTag("review-group-PregnancyVisit[1].exam").performClick()
            scroll("review-field-PregnancyVisit[1].weight_kg")
            compose.onNodeWithTag("review-field-PregnancyVisit[1].weight_kg").performTextReplacement("66")
            scroll("review-group-PregnancyVisit[0]")
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            scroll("review-group-PregnancyVisit[0].exam")
            compose.onNodeWithTag("review-group-PregnancyVisit[0].exam").performClick()
            scroll("review-field-PregnancyVisit[0].weight_kg")
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertTextContains("65.5")
            // Closing this parent directly must also forget the open child.
            scroll("review-group-PregnancyVisit[0]")
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            compose.onNodeWithTag("collapse-all").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            scroll("review-group-PregnancyVisit[0]")
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertDoesNotExist()
            scroll("review-group-PregnancyVisit[0].exam")
            compose.onNodeWithTag("review-group-PregnancyVisit[0].exam").performClick()
            scroll("review-field-PregnancyVisit[0].weight_kg")
            compose.onNodeWithTag("review-field-PregnancyVisit[0].weight_kg").assertTextContains("65.5")
            // An error must not hide behind a collapsed patient section or discard visit edits.
            compose.runOnIdle { vm.save() }
            compose.waitUntil(15000) { vm.state.value.error!=null }
            compose.waitForIdle()
            compose.onNodeWithTag("review-error").assertIsDisplayed()
            compose.onNodeWithTag("review-field-cin").performTextReplacement("ACCORDION-TEST-CIN")
            scroll("review-group-PregnancyVisit[0]")
            compose.onNodeWithTag("review-group-PregnancyVisit[0]").performClick()
            compose.waitForIdle()
            val screenshot=File(context.getExternalFilesDir("validation"),"review-accordion.png")
            compose.onRoot().captureToImage().asAndroidBitmap().let { bitmap -> screenshot.outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it) } }
            compose.runOnIdle { vm.save() }
            compose.waitUntil(15000) { vm.state.value.savedRecordId!=null || vm.state.value.error!=null }
            assertNull(vm.state.value.error)
            val saved=checkNotNull(records.get(checkNotNull(vm.state.value.savedRecordId)))
            assertEquals("ACCORDION-TEST-CIN",saved.patient.cin)
            assertEquals(65.5,checkNotNull(saved.fields["PregnancyVisit[0].weight_kg"]).toDouble(),0.0)
            assertEquals(66.0,checkNotNull(saved.fields["PregnancyVisit[1].weight_kg"]).toDouble(),0.0)
        } finally { compose.runOnIdle { visible.value=false };db.close() }
    }
}
