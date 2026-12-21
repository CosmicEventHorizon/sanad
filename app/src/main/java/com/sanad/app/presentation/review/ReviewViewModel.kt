package com.sanad.app.presentation.review

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.application.services.RecordService
import com.sanad.app.application.services.ScanWorkflowService
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class ReviewUiState(
    val draft: RecordDraft? = null,
    val saving: Boolean = false,
    val savedRecordId: String? = null,
    val error: String? = null,
)

class ReviewViewModel(
    workflow: ScanWorkflowService,
    private val recordService: RecordService,
) : ViewModel() {
    private val _state = MutableStateFlow(ReviewUiState(draft = workflow.latestForm.value?.let(RecordDraft::from)))
    val state = _state.asStateFlow()

    fun update(key: String, value: String) {
        val draft=_state.value.draft ?: return
        val updated=when(key) {
            "cin" -> draft.copy(cin=value,formFields=if(draft.formType=="MotherHistory") draft.formFields+("cin" to value) else draft.formFields)
            "first_name" -> draft.copy(firstName=value)
            "last_name" -> draft.copy(lastName=value)
            "date_of_birth" -> draft.copy(dateOfBirth=value)
            else -> if(key in draft.formFields) draft.copy(formFields=draft.formFields+(key to value)) else draft
        }
        _state.value=_state.value.copy(draft=updated.copy(lowConfidenceKeys=updated.lowConfidenceKeys-key),error=null)
    }

    fun save() {
        val draft = _state.value.draft ?: return
        viewModelScope.launch {
            _state.value = _state.value.copy(saving = true, error = null)
            runCatching { recordService.saveVerified(draft) }
                .onSuccess { _state.value = _state.value.copy(saving = false, savedRecordId = it) }
                .onFailure { _state.value = _state.value.copy(saving = false, error = it.message) }
        }
    }
}
