package com.sanad.app.application.services

import com.sanad.app.domain.model.Patient
import com.sanad.app.domain.repository.IPatientRepository

class PatientService(private val patientRepository: IPatientRepository) {
    suspend fun save(patient: Patient) {
        require(patient.id.isNotBlank()) { "Patient ID is required" }
        require(patient.cin.isNotBlank()) { "CIN is required" }
        patientRepository.save(patient)
    }

    suspend fun findByCin(cin: String) = patientRepository.findByCin(cin)

    suspend fun get(id: String) = patientRepository.findById(id)
    fun observeAll() = patientRepository.observeAll()
}
