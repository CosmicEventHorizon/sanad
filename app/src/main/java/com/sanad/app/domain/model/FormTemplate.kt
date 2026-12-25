package com.sanad.app.domain.model

data class FormTemplate(
    val id: String,
    val displayName: String,
    val version: Int,
    val fieldKeys: List<String>,
)

data class RecognizedField @JvmOverloads constructor(
    val key: String,
    val value: String,
    val confidence: Float,
    val rawValue: String = value,
)

data class ProcessedForm(
    val formType: String,
    val sourceImageUri: String,
    val fields: List<RecognizedField>,
    val formTypeNeedsReview: Boolean = false,
    val pageAlignmentNeedsReview: Boolean = false,
    val recordData: String = "{}",
)

data class FormProcessingResult(
    val fields: List<RecognizedField>,
    val pageAlignmentNeedsReview: Boolean = false,
    val recordData: String? = null,
)
