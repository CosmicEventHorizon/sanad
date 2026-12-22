package com.sanad.app.domain.model

data class SessionPatient(val cin: String, val firstName: String, val lastName: String, val dateOfBirth: String = "", val patientId: String? = null) {
    val fullName get() = listOf(firstName,lastName).filter { it.isNotBlank() }.joinToString(" ")
}
data class SessionForm(val recordId: String, val formType: String)
data class PatientSession(val id: String, val patient: SessionPatient, val forms: List<SessionForm> = emptyList())
