package com.sanad.app.presentation.patients

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.sanad.app.R
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.SessionPatient
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class PatientEntryState(val cin: String = "",val firstName: String = "",val lastName: String = "",val dateOfBirth: String = "",val busy: Boolean = false,val error: Int? = null)
class PatientSessionViewModel(private val sessions: PatientSessionService,private val patients: PatientService,private val workflow: ScanWorkflowService): ViewModel() {
    val active=sessions.active
    private val mutable=MutableStateFlow(PatientEntryState())
    val entry=mutable.asStateFlow()
    fun update(key: String,value: String) {
        if(active.value!=null || mutable.value.busy)return
        mutable.update { old -> when(key) {
            "cin"->old.copy(cin=value,error=null)
            "first_name"->old.copy(firstName=value,error=null)
            "last_name"->old.copy(lastName=value,error=null)
            "date_of_birth"->old.copy(dateOfBirth=value,error=null)
            else->old
        } }
    }
    fun begin() {
        if(active.value!=null || mutable.value.busy)return
        val draft=mutable.value
        if(draft.cin.isBlank()) { mutable.update { it.copy(error=R.string.session_cin_error) };return }
        mutable.update { it.copy(busy=true,error=null) }
        viewModelScope.launch {
            try {
                val existing=patients.findByCin(draft.cin.trim())
                val first=draft.firstName.trim().ifBlank { existing?.firstName.orEmpty() }
                val last=draft.lastName.trim().ifBlank { existing?.lastName.orEmpty() }
                if(first.isBlank() && last.isBlank()) { mutable.update { it.copy(error=R.string.session_name_error) };return@launch }
                val rawDate=draft.dateOfBirth.trim().ifBlank { existing?.dateOfBirth.orEmpty() }
                val date=runCatching { FieldValues(mapOf("date_of_birth" to rawDate)).date("date_of_birth").orEmpty() }.getOrElse {
                    mutable.update { it.copy(error=R.string.session_date_error) };return@launch
                }
                workflow.clear()
                sessions.start(SessionPatient(draft.cin,first,last,date))
                mutable.value=PatientEntryState()
            } catch(cancelled: kotlinx.coroutines.CancellationException) { throw cancelled }
            catch(_: Exception) { mutable.update { it.copy(error=R.string.session_start_error) } }
            finally { mutable.update { it.copy(busy=false) } }
        }
    }
    fun finish() { workflow.clear();sessions.finish();mutable.value=PatientEntryState() }
}
