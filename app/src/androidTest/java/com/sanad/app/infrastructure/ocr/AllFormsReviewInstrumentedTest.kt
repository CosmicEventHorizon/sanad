package com.sanad.app.infrastructure.ocr

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.R
import com.sanad.app.application.services.PatientService
import com.sanad.app.application.services.RecordService
import com.sanad.app.application.services.ScanService
import com.sanad.app.application.services.ScanWorkflowService
import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.service.IFieldExtractionService
import com.sanad.app.domain.service.IFormClassificationService
import com.sanad.app.domain.service.IFormProcessingService
import com.sanad.app.domain.service.IFormRecognitionService
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.repository.MedicalRecordRepository
import com.sanad.app.infrastructure.persistence.repository.PatientRepository
import com.sanad.app.presentation.review.ReviewScreen
import com.sanad.app.presentation.review.ReviewViewModel
import com.sanad.app.presentation.theme.SanadTheme
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Rule
import org.junit.Test
import java.io.File

/** Replay real device OCR values through UI and isolated SQLite, without user-data writes. */
class AllFormsReviewInstrumentedTest {
    @get:Rule val compose=createComposeRule()

    @Test fun allEightFormsCanBeReviewedEditedAndSaved() = runBlocking {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val input=JSONObject(File(context.filesDir,"dayone_device_validation.json").readText()).getJSONArray("pages")
        assertEquals(8,input.length())
        val database=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
        val repository=MedicalRecordRepository(database.medicalRecordDao())
        val records=RecordService(repository,PatientService(PatientRepository(database.patientDao())))
        val selected=mutableStateOf<ReviewViewModel?>(null)
        val reports=JSONArray()
        compose.setContent { selected.value?.let { vm -> SanadTheme { ReviewScreen(vm,onBack={},onSaved={}) } } }
        try {
            for (index in 0 until input.length()) {
                val page=input.getJSONObject(index);val form=page.getString("form_id")
                val comparisons=page.getJSONArray("fields")
                val fields=(0 until comparisons.length()).map { i ->
                    val field=comparisons.getJSONObject(i)
                    RecognizedField(field.getString("field"),field.getString("actual"),.9f)
                }
                val workflow=ScanWorkflowService(ScanService(
                    object:IFormClassificationService { override suspend fun classify(imageUri:String)=form },
                    object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
                    object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
                    object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String)=fields },
                ))
                workflow.process("fixture://$form")
                val vm=ReviewViewModel(workflow,records)
                compose.runOnIdle { selected.value=vm }
                val dateLabel=context.getString(R.string.visit_date)
                compose.onNodeWithText(dateLabel).assertExists().performScrollTo().performTextReplacement("2026-12-01")
                compose.runOnIdle {
                    vm.update("patientId","SYNTHETIC-DEVICE-TEST-${index+1}")
                    vm.update("patientName","Synthetic device UI test")
                }
                val draft=checkNotNull(vm.state.value.draft)
                assertEquals("2026-12-01",draft.visitDate)
                assertEquals(fields.associate { it.key to it.value },draft.formFields)
                // A field at the end of the template must remain in the review
                // semantics tree, including cells in the large current-pregnancy table.
                val template=com.sanad.runtime.OtaAssets(context).open("forms/$form/template.json").bufferedReader().use { JSONObject(it.readText()) }
                val definitions=template.getJSONArray("sections").getJSONObject(0).getJSONArray("fields")
                val finalKey=fields.last().key
                val definition=(0 until definitions.length()).map { definitions.getJSONObject(it) }.first { it.getString("id")==finalKey }
                val labelId=context.resources.getIdentifier(definition.getString("label_string_resource"),"string",context.packageName)
                compose.onNodeWithText(context.getString(labelId)).assertExists()
                compose.runOnIdle { vm.save() }
                compose.waitUntil(timeoutMillis=10000) { vm.state.value.savedRecordId!=null || vm.state.value.error!=null }
                assertEquals(null,vm.state.value.error)
                val id=vm.state.value.savedRecordId
                assertNotNull(id)
                val saved=checkNotNull(records.get(checkNotNull(id)))
                assertEquals(draft.formFields,saved.formData)
                assertEquals(form,saved.formType)
                assertEquals("2026-12-01",saved.visitDate)
                reports.put(JSONObject().put("form_id",form).put("replayed_fields",fields.size).put("review_date_editable",true).put("saved_fields_equal",true))
                File(context.filesDir,"dayone_ui_validation.json").writeText(JSONObject().put("forms",reports).put("isolated_in_memory_database",true).put("complete",false).toString(2))
            }
            File(context.filesDir,"dayone_ui_validation.json").writeText(JSONObject().put("forms",reports).put("isolated_in_memory_database",true).put("complete",true).toString(2))
        } finally {
            compose.runOnIdle { selected.value=null }
            database.close()
        }
    }
}
