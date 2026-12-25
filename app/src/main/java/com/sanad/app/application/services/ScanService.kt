package com.sanad.app.application.services

import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.service.IFieldExtractionService
import com.sanad.app.domain.service.IFormClassificationService
import com.sanad.app.domain.service.IFormRecognitionService
import com.sanad.app.domain.service.IFormProcessingService

class ScanService(
    private val classificationService: IFormClassificationService,
    private val recognitionService: IFormRecognitionService,
    private val extractionService: IFieldExtractionService,
    private val formProcessingService: IFormProcessingService? = null,
) {
    suspend fun process(imageUri: String): ProcessedForm {
        require(imageUri.isNotBlank()) { "An image is required" }
        val classification = classificationService.classifyWithEvidence(imageUri)
        val formType = classification.formType
        fun review(fields: List<com.sanad.app.domain.model.RecognizedField>): List<com.sanad.app.domain.model.RecognizedField> {
            val cap=if(classification.needsReview) minOf(.5f,classification.confidence) else classification.confidence
            return fields.map { it.copy(confidence=minOf(it.confidence,cap)) }
        }
        formProcessingService?.let {
            return ProcessedForm(formType, imageUri, review(com.sanad.app.infrastructure.ocr.FormFieldValidation.adjust(formType,it.process(imageUri, formType))))
        }
        val rawText = recognitionService.recognizeText(imageUri)
        return ProcessedForm(formType, imageUri, review(com.sanad.app.infrastructure.ocr.FormFieldValidation.adjust(formType,extractionService.extract(rawText, formType))))
    }
}
