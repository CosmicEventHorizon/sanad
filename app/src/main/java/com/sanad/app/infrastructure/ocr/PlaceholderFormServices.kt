package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.service.IConfidenceScoringService
import com.sanad.app.domain.service.IFieldExtractionService
import com.sanad.app.domain.service.IFormClassificationService
import com.sanad.app.domain.service.IFormRecognitionService
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class PlaceholderFormClassificationService : IFormClassificationService {
    override suspend fun classify(imageUri: String): String = "RecordDetails"
}

class PlaceholderFormRecognitionService : IFormRecognitionService {
    override suspend fun recognizeText(imageUri: String): String {
        delay(650)
        return "placeholder-recognized-text"
    }
}

class PlaceholderFieldExtractionService : IFieldExtractionService {
    override suspend fun extract(rawText: String, formType: String): List<RecognizedField> {
        // TODO(capture-fallback): no validated generic extractor; never return demo patient data.
        return emptyList()
    }
}

class ConfidenceScoringService(private val threshold: Float = FieldReviewPolicy.TEXT_THRESHOLD) : IConfidenceScoringService {
    override fun needsReview(confidence: Float) = confidence < threshold
}
