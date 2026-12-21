package com.sanad.app.application.services
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.model.Record
import com.sanad.app.domain.repository.IRecordRepository
import com.sanad.app.domain.schema.FormType
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import java.util.UUID
class RecordService(private val repository: IRecordRepository,private val patientService: PatientService) {
    fun observeRecords(query: String = "") = if(query.isBlank()) repository.observeAll() else repository.search(query.trim())
    suspend fun get(id: String) = repository.findById(id)
    suspend fun saveVerified(draft: RecordDraft): String {
        val cin=draft.cin.trim();require(cin.isNotBlank()) { "CIN is required" }
        val type=FormType.valueOf(draft.formType);val existing=patientService.findByCin(cin)
        val dob=FieldValues(mapOf("date_of_birth" to draft.dateOfBirth)).date("date_of_birth")
        val patient=Patient(existing?.id ?: UUID.randomUUID().toString(),cin,draft.firstName.trim().ifBlank { null } ?: existing?.firstName,draft.lastName.trim().ifBlank { null } ?: existing?.lastName,dob ?: existing?.dateOfBirth)
        val fields=draft.formFields.mapValues { it.value.trim() }.toMutableMap()
        if(type==FormType.MotherHistory) {
            require(fields["cin"].isNullOrBlank() || fields["cin"]==cin) { "Patient CIN and MotherHistory CIN must match" };fields["cin"]=cin
        }
        val id=UUID.randomUUID().toString()
        repository.save(patient,Record(id,patient.id,type,reviewStatus=true),fields)
        return id
    }
}
