package com.sanad.app.presentation

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.joinAll
import com.sanad.app.di.AppContainer
import com.sanad.app.application.services.*
import com.sanad.app.presentation.records.RecordsViewModel
import com.sanad.app.presentation.review.ReviewViewModel
import com.sanad.app.presentation.scanning.ScanViewModel
import com.sanad.app.presentation.patients.PatientSessionViewModel

class SanadViewModelFactory(
    private val workflow: ScanWorkflowService,
    private val records: RecordService,
    private val sessions: PatientSessionService,
    private val patients: PatientService,
    private val lastSyncedAt: kotlinx.coroutines.flow.StateFlow<Long?> = kotlinx.coroutines.flow.MutableStateFlow(null),
): ViewModelProvider.Factory {
    private val jobs = mutableListOf<Job>()
    suspend fun awaitCleared() { jobs.toList().joinAll() }
    constructor(container: AppContainer): this(container.scanWorkflowService,container.recordService,container.patientSessionService,container.patientService,container.lastSyncedAt)
    @Suppress("UNCHECKED_CAST")
    override fun <T : ViewModel> create(modelClass: Class<T>): T = when {
        modelClass.isAssignableFrom(ScanViewModel::class.java) -> ScanViewModel(workflow)
        modelClass.isAssignableFrom(ReviewViewModel::class.java) -> ReviewViewModel(workflow,records)
        modelClass.isAssignableFrom(RecordsViewModel::class.java) -> RecordsViewModel(records)
        modelClass.isAssignableFrom(PatientSessionViewModel::class.java) -> PatientSessionViewModel(sessions,patients,workflow,records,lastSyncedAt)
        else -> error("Unknown ViewModel: ${modelClass.name}")
    }.also { jobs += checkNotNull(it.viewModelScope.coroutineContext[Job]) } as T
}
