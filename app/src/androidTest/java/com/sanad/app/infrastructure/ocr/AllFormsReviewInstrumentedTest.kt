package com.sanad.app.infrastructure.ocr
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performTextReplacement
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.R
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.*
import com.sanad.app.domain.schema.FormType
import com.sanad.app.domain.service.*
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.repository.*
import com.sanad.app.presentation.review.*
import com.sanad.app.presentation.theme.SanadTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
class AllFormsReviewInstrumentedTest {
 @get:Rule val compose=createComposeRule()
 @Test fun allEightFormsCanBeReviewedEditedAndSaved() = runBlocking {
  val context=InstrumentationRegistry.getInstrumentation().targetContext
  val db=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
  val repository=RecordRepository(db);val records=RecordService(repository,PatientService(PatientRepository(db.schemaDao())),com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore(context))
  val selected=mutableStateOf<ReviewViewModel?>(null)
  compose.setContent { selected.value?.let { vm -> SanadTheme { ReviewScreen(vm,onBack={},onSaved={}) } } }
  try {
   for((index,type) in FormType.entries.withIndex()) {
    val field=when(type) { FormType.RecordDetails -> "region" to "Test region"; FormType.MotherHistory -> "age_years" to "28"; FormType.Pregnancy -> "height_cm" to "165"; else -> (if(type==FormType.Delivery) "delivery_date" else "consultation_date") to "2026-12-20" }
    val workflow=ScanWorkflowService(ScanService(
     object:IFormClassificationService { override suspend fun classify(imageUri:String)=type.name },
     object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
     object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
     object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String)=listOf(RecognizedField(field.first,field.second,.9f)) },
    ))
    val image=java.io.File(context.cacheDir,"review-${type.name}.png")
    InstrumentationRegistry.getInstrumentation().context.assets.open("dayone/${type.name}.png").use { input -> image.outputStream().use { input.copyTo(it) } }
    workflow.process(android.net.Uri.fromFile(image).toString());val vm=ReviewViewModel(workflow,records)
    compose.runOnIdle { selected.value=vm }
    compose.onNodeWithText(context.getString(R.string.patient_cin)).performTextReplacement("TEST-CIN-$index")
    compose.runOnIdle { vm.update("first_name","Amina");vm.update("last_name","Test");vm.save() }
    compose.waitUntil(15000) { vm.state.value.savedRecordId!=null || vm.state.value.error!=null }
    assertNull(vm.state.value.error)
    val saved=checkNotNull(records.get(checkNotNull(vm.state.value.savedRecordId)))
    image.delete();assertEquals(1,saved.recordImages?.size);assertNotNull(com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore(context).resolve(checkNotNull(saved.recordImages).single()))
    assertEquals(type.name,saved.formType);assertEquals("TEST-CIN-$index",saved.patient.cin);assertTrue(saved.reviewStatus)
    if(field.first=="height_cm") assertEquals(field.second.toDouble(),checkNotNull(saved.fields[field.first]).toDouble(),0.0)
    else assertEquals(field.second,saved.fields[field.first])
   }
  } finally { compose.runOnIdle { selected.value=null };db.close() }
 }
}
