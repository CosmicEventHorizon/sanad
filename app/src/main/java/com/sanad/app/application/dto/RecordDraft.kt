package com.sanad.app.application.dto
import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.schema.FormType
/** Transient review state, split into typed relational rows when saved. */
data class RecordDraft(val cin: String = "", val firstName: String = "", val lastName: String = "", val dateOfBirth: String = "", val formFields: Map<String,String> = emptyMap(), val formType: String = FormType.RecordDetails.name, val sourceImageUri: String? = null, val lowConfidenceKeys: Set<String> = emptySet(), val additionalImageUris: List<String> = emptyList(), val selectedPatientId: String? = null, val formTypeNeedsReview: Boolean = false, val pageAlignmentNeedsReview: Boolean = false) {
    companion object {
        fun from(form: ProcessedForm) = RecordDraft(
            cin=form.fields.firstOrNull { it.key=="cin" }?.value.orEmpty(),
            // TODO(capture-patient): never guess first/last name or DOB from a combined
            // handwritten name. These can be supplied explicitly during review.
            // Every schema field stays available when a detector misses a label or crop.
            formFields=com.sanad.app.domain.schema.SchemaFields.types.getValue(form.formType).keys.associateWith { "" }+form.fields.associate { it.key to it.value },formType=form.formType,sourceImageUri=form.sourceImageUri,
            lowConfidenceKeys=com.sanad.app.infrastructure.ocr.FieldReviewPolicy.flaggedKeys(form.formType,form.fields),
            formTypeNeedsReview=form.formTypeNeedsReview,pageAlignmentNeedsReview=form.pageAlignmentNeedsReview,
        )
    }
    fun forPatient(patient: com.sanad.app.domain.model.SessionPatient) = copy(
        cin=patient.cin,firstName=patient.firstName,lastName=patient.lastName,dateOfBirth=patient.dateOfBirth,selectedPatientId=patient.patientId,
        formFields=if(formType=="MotherHistory")formFields+("cin" to patient.cin) else formFields,
        lowConfidenceKeys=lowConfidenceKeys-setOf("cin","first_name","last_name","date_of_birth"),
    )
}
