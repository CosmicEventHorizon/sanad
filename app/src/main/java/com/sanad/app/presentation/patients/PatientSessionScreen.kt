package com.sanad.app.presentation.patients

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.PhotoLibrary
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
import com.sanad.app.presentation.components.FrenchFormTitles

@Composable
fun PatientSessionScreen(viewModel: PatientSessionViewModel,onBack: ()->Unit,onScan: (String)->Unit,onUpload: (String,String)->Unit,onRecord: (String)->Unit) {
    val session by viewModel.active.collectAsStateWithLifecycle()
    val entry by viewModel.entry.collectAsStateWithLifecycle()
    var pickerSession by rememberSaveable { mutableStateOf<String?>(null) }
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val id=pickerSession;pickerSession=null
        if(uri!=null && id!=null && viewModel.active.value?.id==id)onUpload(uri.toString(),id)
    }
    Column(Modifier.fillMaxSize().imePadding()) {
        Surface(shadowElevation=1.dp) { ScreenHeader(R.string.session_title,onBack) }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp)) {
            val current=session
            if(current==null) {
                Text(stringResource(R.string.session_entry_hint),style=MaterialTheme.typography.bodyLarge,modifier=Modifier.padding(bottom=18.dp))
                listOf("cin" to R.string.patient_cin,"first_name" to R.string.patient_first_name,"last_name" to R.string.patient_last_name,"date_of_birth" to R.string.date_of_birth).forEach { (key,label) ->
                    val value=when(key) { "cin"->entry.cin;"first_name"->entry.firstName;"last_name"->entry.lastName;else->entry.dateOfBirth }
                    OutlinedTextField(value,{ viewModel.update(key,it) },label={ Text(stringResource(label)+(if(key=="cin")" *" else "")) },singleLine=true,enabled=!entry.busy,
                        modifier=Modifier.fillMaxWidth().padding(bottom=12.dp).testTag("patient-entry-$key"))
                }
                entry.error?.let { Text(stringResource(it),color=MaterialTheme.colorScheme.error,modifier=Modifier.testTag("patient-entry-error")) }
            } else {
                Card(Modifier.fillMaxWidth(),colors=CardDefaults.cardColors(containerColor=MaterialTheme.colorScheme.primaryContainer)) {
                    Column(Modifier.padding(20.dp)) {
                        Text(current.patient.fullName,style=MaterialTheme.typography.headlineSmall,modifier=Modifier.testTag("active-patient-name"))
                        Text("${stringResource(R.string.patient_cin)}: ${current.patient.cin}",modifier=Modifier.testTag("active-patient-cin"))
                        if(current.patient.dateOfBirth.isNotBlank())Text("${stringResource(R.string.date_of_birth)}: ${current.patient.dateOfBirth}")
                    }
                }
                Text(stringResource(R.string.session_active_hint),style=MaterialTheme.typography.bodyMedium,modifier=Modifier.padding(vertical=18.dp))
                Button(onClick={ onScan(current.id) },modifier=Modifier.fillMaxWidth().height(56.dp).testTag("patient-scan")) {
                    Icon(Icons.Rounded.CameraAlt,null);Spacer(Modifier.width(10.dp));Text(stringResource(R.string.scan_form))
                }
                OutlinedButton(onClick={ pickerSession=current.id;picker.launch("image/*") },modifier=Modifier.fillMaxWidth().padding(top=10.dp).height(56.dp)) {
                    Icon(Icons.Rounded.PhotoLibrary,null);Spacer(Modifier.width(10.dp));Text(stringResource(R.string.upload_image))
                }
                Text(stringResource(R.string.session_saved_forms,current.forms.size),style=MaterialTheme.typography.titleMedium,modifier=Modifier.padding(top=24.dp,bottom=12.dp))
                if(current.forms.isEmpty())Text(stringResource(R.string.session_no_forms),color=MaterialTheme.colorScheme.onSurfaceVariant)
                current.forms.forEach { form ->
                    OutlinedCard(Modifier.fillMaxWidth().padding(bottom=8.dp).clickable { onRecord(form.recordId) }) {
                        Text(FrenchFormTitles.forForm(form.formType),modifier=Modifier.padding(16.dp),style=MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }
        Surface(shadowElevation=6.dp) {
            if(session==null)Button(onClick=viewModel::begin,enabled=!entry.busy,modifier=Modifier.fillMaxWidth().padding(20.dp).navigationBarsPadding().height(56.dp).testTag("patient-begin")) {
                if(entry.busy)CircularProgressIndicator(Modifier.size(20.dp),strokeWidth=2.dp) else Text(stringResource(R.string.session_begin))
            } else OutlinedButton(onClick=viewModel::finish,modifier=Modifier.fillMaxWidth().padding(20.dp).navigationBarsPadding().height(56.dp).testTag("patient-finish")) {
                Text(stringResource(R.string.session_finish))
            }
        }
    }
}
