package com.sanad.app.application.dto
import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.schema.FormType
import com.sanad.app.domain.model.DateParts
import com.sanad.app.infrastructure.ocr.PostReadParser
/** Transient review state, split into typed relational rows when saved. */
data class RecordDraft(val cin: String = "", val firstName: String = "", val lastName: String = "", val dateOfBirth: String = "", val formFields: Map<String,String> = emptyMap(), val formType: String = FormType.RecordDetails.name, val sourceImageUri: String? = null, val lowConfidenceKeys: Set<String> = emptySet(), val additionalImageUris: List<String> = emptyList(), val selectedPatientId: String? = null, val formTypeNeedsReview: Boolean = false, val pageAlignmentNeedsReview: Boolean = false, val dates: Map<String,DateParts> = emptyMap(), val originalReadings: Map<String,String> = emptyMap(), val seenFieldKeys: Set<String> = emptySet(), val recordData: String = "{}") {
    companion object {
        fun from(form: ProcessedForm):RecordDraft {
            val fields=PostReadParser.fields(form.formType,form.fields)
            val types=com.sanad.app.domain.schema.SchemaFields.types.getValue(form.formType)
            val values=types.keys.associateWith { "" }+fields.associate { it.key to it.value }
            return RecordDraft(
            cin=fields.firstOrNull { it.key=="cin" }?.value.orEmpty(),
            // TODO(capture-patient): never guess first/last name or DOB from a combined
            // handwritten name. These can be supplied explicitly during review.
            // Every schema field stays available when a detector misses a label or crop.
            formFields=values,formType=form.formType,sourceImageUri=form.sourceImageUri,
            lowConfidenceKeys=com.sanad.app.infrastructure.ocr.FieldReviewPolicy.flaggedKeys(form.formType,fields),
            formTypeNeedsReview=form.formTypeNeedsReview,pageAlignmentNeedsReview=form.pageAlignmentNeedsReview,
            dates=types.filterValues { it=="DATE" }.keys.associateWith { PostReadParser.date(values[it].orEmpty()) },
            originalReadings=form.fields.associate { it.key to it.rawValue },
            recordData=if(form.recordData=="{}")com.sanad.app.infrastructure.ocr.RawRecordData.fromFields(form.formType,form.fields) else form.recordData,
        )
        }
    }
    fun date(key:String)=dates[key] ?: PostReadParser.date(if(key=="date_of_birth")dateOfBirth else formFields[key].orEmpty())
    fun forPatient(patient: com.sanad.app.domain.model.SessionPatient) = copy(
        cin=patient.cin,firstName=patient.firstName,lastName=patient.lastName,dateOfBirth=patient.dateOfBirth,selectedPatientId=patient.patientId,
        formFields=if(formType=="MotherHistory")formFields+("cin" to patient.cin) else formFields,
        lowConfidenceKeys=lowConfidenceKeys-setOf("cin","first_name","last_name","date_of_birth"),
        dates=dates+("date_of_birth" to PostReadParser.date(patient.dateOfBirth)),
    )
}
