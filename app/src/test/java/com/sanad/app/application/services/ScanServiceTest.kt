package com.sanad.app.application.services

import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.service.IFieldExtractionService
import com.sanad.app.domain.service.IFormClassificationService
import com.sanad.app.domain.service.IFormRecognitionService
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

class ScanServiceTest {
    @Test fun `uncertain form and page are scan warnings without lowering every field score`() = runTest {
        val service=ScanService(
            object:IFormClassificationService {
                override suspend fun classify(imageUri:String):String=error("Use evidence-bearing result")
                override suspend fun classifyWithEvidence(imageUri:String)=com.sanad.app.domain.model.FormClassification("MotherHistory",.99f,true)
            },
            object:IFormRecognitionService { override suspend fun recognizeText(imageUri:String)=error("Use the processing pipeline") },
            object:IFieldExtractionService { override suspend fun extract(rawText:String,formType:String)=error("Use the processing pipeline") },
            object:com.sanad.app.domain.service.IFormProcessingService {
                override suspend fun process(imageUri:String,formType:String)=listOf(RecognizedField("age_years","29",.99f))
                override suspend fun processWithEvidence(imageUri:String,formType:String)=
                    com.sanad.app.domain.model.FormProcessingResult(process(imageUri,formType),true)
            },
        )
        val result=service.process("file://form.jpg")
        assertEquals("MotherHistory",result.formType)
        assertEquals("29",result.fields.single().value)
        assertEquals(.99f,result.fields.single().confidence,0f)
        assertEquals(true,result.formTypeNeedsReview)
        assertEquals(true,result.pageAlignmentNeedsReview)
        val draft=com.sanad.app.application.dto.RecordDraft.from(result)
        assertEquals(emptySet<String>(),draft.lowConfidenceKeys)
        assertEquals(true,draft.formTypeNeedsReview)
        assertEquals(true,draft.pageAlignmentNeedsReview)
    }

    @Test
    fun `process orchestrates classification recognition and extraction`() = runTest {
        val service = ScanService(
            classificationService = object : IFormClassificationService { override suspend fun classify(imageUri: String) = "ANC" },
            recognitionService = object : IFormRecognitionService { override suspend fun recognizeText(imageUri: String) = "raw" },
            extractionService = object : IFieldExtractionService {
                override suspend fun extract(rawText: String, formType: String) = listOf(RecognizedField("patientId", "P-1", .9f))
            },
        )
        val result = service.process("file://form.jpg")
        assertEquals("ANC", result.formType)
        assertEquals("P-1", result.fields.single().value)
    }

    @Test(expected = IllegalArgumentException::class)
    fun `process rejects blank image`() = runTest {
        ScanService(
            object : IFormClassificationService { override suspend fun classify(imageUri: String) = "" },
            object : IFormRecognitionService { override suspend fun recognizeText(imageUri: String) = "" },
            object : IFieldExtractionService { override suspend fun extract(rawText: String, formType: String) = emptyList<RecognizedField>() },
        ).process("")
    }
}
