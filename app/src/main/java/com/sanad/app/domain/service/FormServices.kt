package com.sanad.app.domain.service

import com.sanad.app.domain.model.RecordWithForm
import com.sanad.app.domain.model.RecognizedField

interface IFormClassificationService {
    suspend fun classify(imageUri: String): String
    suspend fun classifyWithEvidence(imageUri: String): com.sanad.app.domain.model.FormClassification =
        com.sanad.app.domain.model.FormClassification(classify(imageUri))
}

interface IFormRecognitionService {
    suspend fun recognizeText(imageUri: String): String
}

interface IFieldExtractionService {
    suspend fun extract(rawText: String, formType: String): List<RecognizedField>
}

/** Processes a captured form image end-to-end using the form's configured assets. */
interface IFormProcessingService {
    suspend fun process(imageUri: String, formType: String): List<RecognizedField>
    suspend fun processWithEvidence(imageUri: String, formType: String): com.sanad.app.domain.model.FormProcessingResult =
        com.sanad.app.domain.model.FormProcessingResult(process(imageUri,formType))
}

interface IConfidenceScoringService {
    fun needsReview(confidence: Float): Boolean
}

interface IRecordSyncService {
    suspend fun sync(records: List<RecordWithForm>): Result<Int>
    suspend fun syncPatients(patients: List<com.sanad.app.domain.model.Patient>): Result<Int>
}
