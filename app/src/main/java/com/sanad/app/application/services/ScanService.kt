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
        formProcessingService?.let {
            val result=it.processWithEvidence(imageUri,formType)
            return ProcessedForm(formType,imageUri,
                com.sanad.app.infrastructure.ocr.FormFieldValidation.adjust(formType,
                    com.sanad.app.infrastructure.ocr.PostReadParser.fields(formType,result.fields)),
                formTypeNeedsReview=classification.needsReview,pageAlignmentNeedsReview=result.pageAlignmentNeedsReview)
        }
        val rawText = recognitionService.recognizeText(imageUri)
        return ProcessedForm(formType,imageUri,
            com.sanad.app.infrastructure.ocr.FormFieldValidation.adjust(formType,
                com.sanad.app.infrastructure.ocr.PostReadParser.fields(formType,extractionService.extract(rawText,formType))),
            formTypeNeedsReview=classification.needsReview)
    }
}
