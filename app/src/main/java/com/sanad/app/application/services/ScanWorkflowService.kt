package com.sanad.app.application.services

import com.sanad.app.domain.model.ProcessedForm
import com.sanad.app.domain.model.PatientSession
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class ScanWorkflowService(private val scanService: ScanService, private val patients: PatientSessionService? = null) {
    private val _latestForm = MutableStateFlow<ProcessedForm?>(null)
    val latestForm = _latestForm.asStateFlow()

    var latestPatientSession: PatientSession? = null
        private set
    private var generation=0L
    suspend fun process(imageUri: String, expectedSessionId: String? = null): ProcessedForm {
        val patient=patients?.active?.value
        if(patients!=null) {
            requireNotNull(patient) { "Select a patient before scanning" }
            check(expectedSessionId==null || patient.id==expectedSessionId) { "Patient session changed; capture the form again" }
        }
        val run=synchronized(this) { clear();generation }
        val form=scanService.process(imageUri)
        if(patients!=null)check(patients.active.value?.id==patient?.id) { "Patient session ended; scan result discarded" }
        synchronized(this) {
            check(generation==run) { "Scan was cancelled; result discarded" }
            latestPatientSession=patient
            _latestForm.value=form
        }
        return form
    }
    fun requirePatientSession(id: String?) {
        if(patients!=null)check(id!=null && patients.active.value?.id==id) { "Patient session has ended" }
    }
    fun recordSaved(sessionId: String?, recordId: String, formType: String) {
        if(sessionId!=null)patients?.recordSaved(sessionId,recordId,formType)
    }
    @Synchronized fun clear() { generation++;_latestForm.value = null; latestPatientSession=null }
}
