package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.model.RecognizedField
import com.sanad.app.domain.schema.SchemaFields

/** Operating thresholds for composite evidence scores, not accuracy probabilities. */
object FieldReviewPolicy {
    // Text scores multiply OCR and localization evidence. A reliable secondary
    // reader is capped at .65 before that multiplication; .80 was unreachable.
    const val TEXT_THRESHOLD = .35f
    const val CHECKBOX_THRESHOLD = .65f
    const val CHOICE_THRESHOLD = .60f

    fun threshold(form: String,key: String): Float = when(SchemaFields.types[form]?.get(key)) {
        "BOOLEAN" -> CHECKBOX_THRESHOLD
        "ENUM" -> CHOICE_THRESHOLD
        else -> TEXT_THRESHOLD
    }

    fun flaggedKeys(form: String,fields: List<RecognizedField>): Set<String> {
        val nonblank=fields.filter { it.value.isNotBlank() }
        val weak=nonblank.filter { !it.confidence.isFinite() || it.confidence<threshold(form,it.key) }
            .mapTo(mutableSetOf()) { it.key }
        return weak+FormFieldValidation.issues(form,nonblank.associate { it.key to it.value }).keys
    }
}
