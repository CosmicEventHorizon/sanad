package com.sanad.app.domain.model
import com.sanad.app.domain.schema.FormType

data class Record(val id: String, val patientId: String, val formType: FormType, val createdAt: Long = System.currentTimeMillis(), val reviewStatus: Boolean = false, val recordImages: List<String>? = null, val recordData: String = "{}")
/** Reconstructed read model; never persisted as a JSON payload. */
data class RecordWithForm(val record: Record, val patient: Patient, val fields: Map<String,String>, val review: com.sanad.app.domain.service.RecordReview? = null) {
    val displayFields get() = fields + review?.rawValues.orEmpty()
    val id get() = record.id
    val patientId get() = patient.id
    val patientName get() = patient.fullName
    val formType get() = record.formType.name
    val reviewStatus get() = record.reviewStatus
    val recordImages get() = record.recordImages
    val createdAt get() = record.createdAt
    val visitDate get() = fields["consultation_date"].orEmpty().ifBlank { fields["delivery_date"].orEmpty() }
}
