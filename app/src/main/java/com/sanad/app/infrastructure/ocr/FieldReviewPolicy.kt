package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
/** Field warnings depend on the value, never on detector/OCR confidence. */
object FieldReviewPolicy {
    fun flaggedKeys(form: String,fields: List<RecognizedField>): Set<String> {
        val nonblank=fields.filter { it.value.isNotBlank() }
        return FormFieldValidation.issues(form,nonblank.associate { it.key to it.value }).keys
    }
}
