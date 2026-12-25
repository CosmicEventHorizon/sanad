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
                formTypeNeedsReview=classification.needsReview,pageAlignmentNeedsReview=result.pageAlignmentNeedsReview,
                recordData=result.recordData ?: com.sanad.app.infrastructure.ocr.RawRecordData.fromFields(formType,result.fields))
        }
        val rawText = recognitionService.recognizeText(imageUri)
        val rawFields=extractionService.extract(rawText,formType)
        return ProcessedForm(formType,imageUri,
            com.sanad.app.infrastructure.ocr.FormFieldValidation.adjust(formType,
                com.sanad.app.infrastructure.ocr.PostReadParser.fields(formType,rawFields)),
            formTypeNeedsReview=classification.needsReview,
            recordData=com.sanad.app.infrastructure.ocr.RawRecordData.fromFields(formType,rawFields,rawText))
    }
}
