package com.sanad.app.presentation.patients

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.sanad.app.R
import com.sanad.app.application.services.*
import com.sanad.app.domain.model.*
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import java.util.UUID
import com.sanad.app.infrastructure.ocr.PostReadParser

data class PatientEntryState(val cin: String = "",val firstName: String = "",val lastName: String = "",val dateOfBirth: String = "",val busy: Boolean = false,val error: Int? = null,val date:DateParts=DateParts())
class PatientSessionViewModel(
    private val sessions: PatientSessionService,private val patients: PatientService,private val workflow: ScanWorkflowService,
    records: RecordService,val lastSyncedAt: StateFlow<Long?> = MutableStateFlow(null),
): ViewModel() {
    val active=sessions.active
    val savedPatients=patients.observeAll().stateIn(viewModelScope,SharingStarted.WhileSubscribed(5000),emptyList())
    val savedForms=combine(active,records.observeRecords()) { session,forms ->
        if(session==null)emptyList() else forms.filter { if(session.patient.patientId!=null)it.patientId==session.patient.patientId else it.patient.cin==session.patient.cin }.sortedByDescending { it.createdAt }
    }.stateIn(viewModelScope,SharingStarted.WhileSubscribed(5000),emptyList())
    private val mutable=MutableStateFlow(PatientEntryState())
    val entry=mutable.asStateFlow()
    fun update(key: String,value: String) {
        if(mutable.value.busy)return
        mutable.update { old -> when(key) {
            "cin"->old.copy(cin=value,error=null)
            "first_name"->old.copy(firstName=value,error=null)
            "last_name"->old.copy(lastName=value,error=null)
            "date_of_birth"->old.copy(dateOfBirth=value,date=PostReadParser.date(value),error=null)
            else->old
        } }
    }
    fun updateDatePart(part:DatePart,value:String) {
        if(mutable.value.busy)return
        mutable.update { old->
            val date=old.date.with(part,PostReadParser.digits(value.trim()))
            old.copy(date=date,dateOfBirth=date.value(),error=null)
        }
    }
    fun begin(onOpened: ()->Unit = {}) {
        if(mutable.value.busy)return
        val draft=mutable.value
        if(draft.cin.isBlank()) { mutable.update { it.copy(error=R.string.session_cin_error) };return }
        mutable.update { it.copy(busy=true,error=null) }
        viewModelScope.launch {
            try {
                val existing=patients.findByCin(draft.cin.trim())
                val first=PostReadParser.name(draft.firstName).ifBlank { existing?.firstName.orEmpty() }
                val last=PostReadParser.name(draft.lastName).ifBlank { existing?.lastName.orEmpty() }
                if(first.isBlank() && last.isBlank()) { mutable.update { it.copy(error=R.string.session_name_error) };return@launch }
                val rawDate=draft.dateOfBirth.trim().ifBlank { existing?.dateOfBirth.orEmpty() }
                val date=runCatching { FieldValues(mapOf("date_of_birth" to rawDate)).date("date_of_birth").orEmpty() }.getOrElse {
                    mutable.update { it.copy(error=R.string.session_date_error) };return@launch
                }
                val patient=Patient(existing?.id ?: UUID.randomUUID().toString(),draft.cin.trim(),first.ifBlank { null },last.ifBlank { null },date.ifBlank { null })
                patients.save(patient)
                workflow.clear();sessions.finish();sessions.selectSaved(patient)
                mutable.value=PatientEntryState();onOpened()
            } catch(cancelled: kotlinx.coroutines.CancellationException) { throw cancelled }
            catch(_: Exception) { mutable.update { it.copy(error=R.string.session_start_error) } }
            finally { mutable.update { it.copy(busy=false) } }
        }
    }
    fun openSaved(id: String,onOpened: ()->Unit) {
        if(mutable.value.busy)return
        mutable.update { it.copy(busy=true,error=null) }
        viewModelScope.launch {
            try {
                val patient=checkNotNull(patients.get(id))
                workflow.clear();sessions.finish();sessions.selectSaved(patient)
                mutable.value=PatientEntryState();onOpened()
            } catch(cancelled: kotlinx.coroutines.CancellationException) { throw cancelled }
            catch(_: Exception) { mutable.update { it.copy(error=R.string.session_start_error) } }
            finally { mutable.update { it.copy(busy=false) } }
        }
    }
    fun finish() { workflow.clear();sessions.finish();mutable.value=PatientEntryState() }
}
