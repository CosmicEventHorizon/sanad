package com.sanad.app.presentation.review

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.application.services.RecordService
import com.sanad.app.application.services.ScanWorkflowService
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import com.sanad.app.domain.model.DatePart
import com.sanad.app.infrastructure.ocr.PostReadParser

data class ReviewUiState(
    val draft: RecordDraft? = null,
    val saving: Boolean = false,
    val savedRecordId: String? = null,
    val error: String? = null,
    val patientLocked: Boolean = false,
    val patientCinMismatch: Boolean = false,
)

class ReviewViewModel(
    private val workflow: ScanWorkflowService,
    private val recordService: RecordService,
) : ViewModel() {
    private val patientSession=workflow.latestPatientSession
    val patientSessionId get() = patientSession?.id
    private val originalDraft=workflow.latestForm.value?.let(RecordDraft::from)
    private val _state = MutableStateFlow(ReviewUiState(
        draft=originalDraft?.let { draft -> patientSession?.patient?.let(draft::forPatient) ?: draft },
        patientLocked=patientSession!=null,
        patientCinMismatch=patientSession!=null && !originalDraft?.cin.isNullOrBlank() &&
            PostReadParser.identifier(originalDraft!!.cin)!=PostReadParser.identifier(patientSession.patient.cin),
    ))
    val state = _state.asStateFlow()
    fun markFieldSeen(key:String) {
        val draft=_state.value.draft ?: return
        if(key !in draft.lowConfidenceKeys || key in draft.seenFieldKeys)return
        _state.value=_state.value.copy(draft=draft.copy(seenFieldKeys=draft.seenFieldKeys+key))
    }

    fun update(key: String, value: String) {
        val draft=_state.value.draft ?: return
        if(patientSession!=null && key in setOf("cin","first_name","last_name","date_of_birth"))return
        val updated=when(key) {
            "cin" -> draft.copy(cin=value,formFields=if(draft.formType=="MotherHistory") draft.formFields+("cin" to value) else draft.formFields)
            "first_name" -> draft.copy(firstName=value)
            "last_name" -> draft.copy(lastName=value)
            "date_of_birth" -> draft.copy(dateOfBirth=value)
            else -> if(key in draft.formFields) draft.copy(formFields=draft.formFields+(key to value)) else draft
        }
        // Every field warning is derived from current values. Correcting one
        // side of a contradiction must also clear the other side's old warning.
        val parsedFields=updated.formFields.mapValues { (field,text)->PostReadParser.normalize(updated.formType,field,text) }
        val validationFlags=com.sanad.app.infrastructure.ocr.FormFieldValidation.issues(updated.formType,parsedFields).keys
        val nonblankFlags=validationFlags.filterTo(mutableSetOf()) { key->
            when(key) {
                "cin" -> updated.cin
                "first_name" -> updated.firstName
                "last_name" -> updated.lastName
                "date_of_birth" -> updated.dateOfBirth
                else -> updated.formFields[key].orEmpty()
            }.isNotBlank()
        }
        _state.value=_state.value.copy(draft=updated.copy(lowConfidenceKeys=nonblankFlags),error=null)
    }

    fun updateDatePart(key:String,part:DatePart,value:String) {
        val draft=_state.value.draft ?: return
        if(patientSession!=null && key=="date_of_birth")return
        val date=draft.date(key).with(part,PostReadParser.digits(value.trim()))
        update(key,date.value())
        val current=_state.value.draft ?: return
        _state.value=_state.value.copy(draft=current.copy(dates=current.dates+(key to date)))
    }

    fun normalize(key:String) {
        val draft=_state.value.draft ?: return
        if(patientSession!=null && key in setOf("cin","first_name","last_name","date_of_birth"))return
        val value=when(key) { "cin"->draft.cin;"first_name"->draft.firstName;"last_name"->draft.lastName;"date_of_birth"->draft.dateOfBirth;else->draft.formFields[key].orEmpty() }
        val parsed=PostReadParser.normalize(draft.formType,key,value)
        if(parsed!=value)update(key,parsed)
    }

    fun save() {
        val draft = _state.value.draft ?: return
        viewModelScope.launch {
            _state.value = _state.value.copy(saving = true, error = null)
            runCatching { workflow.requirePatientSession(patientSessionId);recordService.saveVerified(draft) }
                .onSuccess { workflow.recordSaved(patientSessionId,it,draft.formType);_state.value = _state.value.copy(saving = false, savedRecordId = it) }
                .onFailure { _state.value = _state.value.copy(saving = false, error = it.message) }
        }
    }
}
