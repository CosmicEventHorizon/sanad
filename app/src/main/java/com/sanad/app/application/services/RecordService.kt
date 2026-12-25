package com.sanad.app.application.services
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.model.Record
import com.sanad.app.domain.repository.IRecordRepository
import com.sanad.app.domain.schema.FormType
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import java.util.UUID
import com.sanad.app.domain.service.IRecordImageStore
import com.sanad.app.domain.service.UnavailableRecordImageStore
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext
class RecordService(private val repository: IRecordRepository,private val patientService: PatientService, private val images: IRecordImageStore = UnavailableRecordImageStore) {
    fun observeRecords(query: String = "") = if(query.isBlank()) repository.observeAll() else repository.search(query.trim())
    suspend fun get(id: String) = repository.findById(id)
    suspend fun saveVerified(draft: RecordDraft): String {
        val cin=draft.cin.trim();require(cin.isNotBlank()) { "CIN is required" }
        val type=FormType.valueOf(draft.formType)
        val existing=if(draft.selectedPatientId!=null)checkNotNull(patientService.get(draft.selectedPatientId)).also {
            require(it.cin==cin) { "Selected patient and CIN must match" }
        } else patientService.findByCin(cin)
        val dob=FieldValues(mapOf("date_of_birth" to com.sanad.app.infrastructure.ocr.PostReadParser.normalize("Patient","date_of_birth",draft.dateOfBirth))).date("date_of_birth")
        val patient=Patient(existing?.id ?: UUID.randomUUID().toString(),cin,com.sanad.app.infrastructure.ocr.PostReadParser.name(draft.firstName).ifBlank { null } ?: existing?.firstName,com.sanad.app.infrastructure.ocr.PostReadParser.name(draft.lastName).ifBlank { null } ?: existing?.lastName,dob ?: existing?.dateOfBirth)
        val fields=draft.formFields.mapValues { (key,value)->com.sanad.app.infrastructure.ocr.PostReadParser.normalize(draft.formType,key,value) }.toMutableMap()
        // Typed syntax must be corrected before storage. Numeric outliers remain saveable:
        // a genuinely unusual measurement is not evidence that its digits should change.
        val types=com.sanad.app.domain.schema.SchemaFields.types.getValue(draft.formType)
        for((key,value) in fields.toMap()) {
            if(value.isBlank() || types[key] !in setOf("INTEGER","REAL","DATE","BOOLEAN","ENUM"))continue
            if(types[key]=="DATE")require(com.sanad.app.infrastructure.ocr.PostReadParser.date(value).problems().isEmpty()) {
                "Complete date for $key: day, month and four-digit year"
            }
            val checked=com.sanad.app.infrastructure.ocr.FormFieldValidation.check(draft.formType,key,value)
            require(!checked.malformed) { "Invalid value for $key; check the source image" }
            fields[key]=checked.value
        }
        if(type==FormType.MotherHistory) {
            require(fields["cin"].isNullOrBlank() || com.sanad.app.infrastructure.ocr.PostReadParser.identifier(fields.getValue("cin"))==com.sanad.app.infrastructure.ocr.PostReadParser.identifier(cin)) { "Patient CIN and MotherHistory CIN must match" };fields["cin"]=cin
        }
        val id=UUID.randomUUID().toString()
        val savedImages=images.save(id,(listOfNotNull(draft.sourceImageUri)+draft.additionalImageUris).distinct())
        try {
            repository.save(patient,Record(id,patient.id,type,reviewStatus=true,recordImages=savedImages),fields)
        } catch (failure: Exception) {
            withContext(NonCancellable) {
                // A cancellation after commit must not remove an image already referenced by Room.
                if (runCatching { repository.findById(id) == null }.getOrDefault(false)) images.remove(savedImages)
            }
            throw failure
        }
        return id
    }
}
