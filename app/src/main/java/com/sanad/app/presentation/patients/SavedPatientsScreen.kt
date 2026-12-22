package com.sanad.app.presentation.patients

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.presentation.components.ScreenHeader

@Composable
fun SavedPatientsScreen(viewModel: PatientSessionViewModel,onBack: ()->Unit,onOpened: ()->Unit) {
    val patients by viewModel.savedPatients.collectAsStateWithLifecycle()
    val state by viewModel.entry.collectAsStateWithLifecycle()
    var query by rememberSaveable { mutableStateOf("") }
    val rows=remember(patients,query) { patients.filter { query.isBlank() || it.cin.contains(query.trim(),true) || it.fullName.contains(query.trim(),true) }.sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it.fullName }) }
    Column(Modifier.fillMaxSize()) {
        Surface(shadowElevation=1.dp) { ScreenHeader(R.string.saved_patients,onBack) }
        OutlinedTextField(query,{ query=it },label={ Text(stringResource(R.string.search_patients)) },singleLine=true,modifier=Modifier.fillMaxWidth().padding(20.dp).testTag("saved-patient-search"))
        state.error?.let { Text(stringResource(it),color=MaterialTheme.colorScheme.error,modifier=Modifier.padding(horizontal=20.dp)) }
        LazyColumn(Modifier.weight(1f).padding(horizontal=20.dp)) {
            if(rows.isEmpty())item { Text(stringResource(if(patients.isEmpty())R.string.no_saved_patients else R.string.no_results),modifier=Modifier.padding(vertical=20.dp)) }
            items(rows,key={ it.id }) { patient ->
                OutlinedCard(Modifier.fillMaxWidth().padding(bottom=10.dp).clickable(enabled=!state.busy) { viewModel.openSaved(patient.id,onOpened) }.testTag("saved-patient-${patient.cin}")) {
                    Column(Modifier.padding(16.dp)) {
                        Text(patient.fullName.ifBlank { patient.cin },style=MaterialTheme.typography.titleMedium)
                        Text("${stringResource(R.string.patient_cin)}: ${patient.cin}",style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}
