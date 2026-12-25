package com.sanad.app.domain.model

/** Best-effort routing plus whether the selected layout needs human review. */
data class FormClassification(val formType: String, val confidence: Float = 1f, val needsReview: Boolean = false)
