package com.sanad.app.application.services

import com.sanad.app.domain.model.*
import com.sanad.app.domain.repository.IPatientSessionStore
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.UUID

/** Patient identity is selected before capture and stays fixed until returning to the patient-entry homepage. */
class PatientSessionService(private val store: IPatientSessionStore? = null) {
    private val mutable = MutableStateFlow(runCatching { store?.load()?.also {
        require(it.id.isNotBlank() && it.patient.cin.isNotBlank())
    } }.getOrNull())
    val active=mutable.asStateFlow()
    @Synchronized fun start(patient: SessionPatient): PatientSession {
        check(mutable.value==null) { "Finish the current patient first" }
        val clean=patient.copy(cin=patient.cin.trim(),firstName=patient.firstName.trim(),lastName=patient.lastName.trim(),dateOfBirth=FieldValues(mapOf("date_of_birth" to patient.dateOfBirth)).date("date_of_birth").orEmpty())
        require(clean.cin.isNotBlank()) { "CIN is required" }
        require(clean.fullName.isNotBlank()) { "Patient name is required" }
        return PatientSession(UUID.randomUUID().toString(),clean).also { store?.save(it);mutable.value=it }
    }
    @Synchronized fun recordSaved(sessionId: String, recordId: String, formType: String) {
        val current=mutable.value ?: return
        if(current.id!=sessionId || current.forms.any { it.recordId==recordId })return
        val updated=current.copy(forms=current.forms+SessionForm(recordId,formType))
        store?.save(updated);mutable.value=updated
    }
    /** Older saved profiles may have no names; preserve their nullable schema data. */
    @Synchronized fun selectSaved(patient: Patient): PatientSession {
        check(mutable.value==null) { "Finish the current patient first" }
        require(patient.cin.isNotBlank())
        return PatientSession(UUID.randomUUID().toString(),SessionPatient(patient.cin,patient.firstName.orEmpty(),patient.lastName.orEmpty(),patient.dateOfBirth.orEmpty(),patient.id)).also { store?.save(it);mutable.value=it }
    }
    @Synchronized fun finish() { store?.save(null);mutable.value=null }
}
