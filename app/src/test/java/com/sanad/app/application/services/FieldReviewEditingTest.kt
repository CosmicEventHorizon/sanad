package com.sanad.app.application.services

import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.*
import com.sanad.app.domain.service.*
import com.sanad.app.presentation.review.ReviewViewModel
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

class FieldReviewEditingTest {
    @Test fun editingDoesNotHideAnOutlierAndCorrectingItClearsTheFlag() = runTest {
        val workflow=ScanWorkflowService(ScanService(
            object:IFormClassificationService { override suspend fun classify(imageUri:String)="Pregnancy" },
            object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)="" },
            object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=emptyList<RecognizedField>() },
            object:IFormProcessingService { override suspend fun process(imageUri:String,formType:String)=listOf(
                RecognizedField("PregnancyVisit[0].platelets_per_ul","270000",.99f),
                RecognizedField("PregnancyVisit[0].systolic_bp_mmhg","70",.99f),
                RecognizedField("PregnancyVisit[0].diastolic_bp_mmhg","90",.99f)) },
        ))
        workflow.process("test://review")
        val patients=object:IPatientRepository {
            override suspend fun save(patient:Patient) { }
            override suspend fun findById(id:String):Patient?=null
            override suspend fun findByCin(cin:String):Patient?=null
            override fun observeAll():Flow<List<Patient>> = flowOf(emptyList())
        }
        val records=object:IRecordRepository {
            override suspend fun save(patient:Patient,record:Record,fields:Map<String,String>) { }
            override suspend fun findById(id:String):RecordWithForm?=null
            override fun observeAll():Flow<List<RecordWithForm>> = flowOf(emptyList())
            override fun search(query:String)=observeAll()
        }
        val vm=ReviewViewModel(workflow,RecordService(records,PatientService(patients)))
        val key="PregnancyVisit[0].platelets_per_ul"
        assertEquals(294,vm.state.value.draft!!.formFields.size)
        val systolic="PregnancyVisit[0].systolic_bp_mmhg";val diastolic="PregnancyVisit[0].diastolic_bp_mmhg"
        assertTrue(systolic in vm.state.value.draft!!.lowConfidenceKeys)
        assertTrue(diastolic in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(systolic,"120")
        assertFalse(systolic in vm.state.value.draft!!.lowConfidenceKeys)
        assertFalse(diastolic in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(key,"2Z0");assertTrue(key in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(key,"270");assertTrue(key in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(key,"270 ");assertTrue(key in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(key,"270000");assertFalse(key in vm.state.value.draft!!.lowConfidenceKeys)
        assertEquals("270000",vm.state.value.draft!!.formFields[key])
        vm.update(key,"");assertFalse(key in vm.state.value.draft!!.lowConfidenceKeys)
        vm.update(key,"   ");assertFalse(key in vm.state.value.draft!!.lowConfidenceKeys)
    }
}
