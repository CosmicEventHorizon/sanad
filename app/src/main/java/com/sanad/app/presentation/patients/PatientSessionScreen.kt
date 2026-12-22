package com.sanad.app.presentation.patients

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.presentation.components.ScreenHeader
import com.sanad.app.presentation.components.FrenchFormTitles
import java.text.DateFormat
import java.util.Date

/** The only screen that offers camera capture or image import. */
@Composable
fun PatientSessionScreen(viewModel: PatientSessionViewModel,onBack: ()->Unit,onScan: (String)->Unit,onUpload: (String,String)->Unit,onRecord: (String)->Unit) {
    val session by viewModel.active.collectAsStateWithLifecycle()
    val forms by viewModel.savedForms.collectAsStateWithLifecycle()
    var pickerSession by rememberSaveable { mutableStateOf<String?>(null) }
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val id=pickerSession;pickerSession=null
        if(uri!=null && id!=null && viewModel.active.value?.id==id)onUpload(uri.toString(),id)
    }
    Column(Modifier.fillMaxSize()) {
        Surface(shadowElevation=1.dp) { ScreenHeader(R.string.patient_details,onBack) }
        val current=session
        if(current!=null)LazyColumn(Modifier.weight(1f).padding(horizontal=20.dp),contentPadding=PaddingValues(vertical=20.dp)) {
            item(key="patient") {
                Card(Modifier.fillMaxWidth(),colors=CardDefaults.cardColors(containerColor=MaterialTheme.colorScheme.primaryContainer)) {
                    Column(Modifier.padding(20.dp)) {
                        Text(current.patient.fullName.ifBlank { current.patient.cin },style=MaterialTheme.typography.headlineSmall,modifier=Modifier.testTag("active-patient-name"))
                        Text("${stringResource(R.string.patient_cin)}: ${current.patient.cin}",modifier=Modifier.testTag("active-patient-cin"))
                        if(current.patient.dateOfBirth.isNotBlank())Text("${stringResource(R.string.date_of_birth)}: ${current.patient.dateOfBirth}")
                    }
                }
                Button(onClick={ onScan(current.id) },modifier=Modifier.fillMaxWidth().padding(top=18.dp).height(56.dp).testTag("patient-scan")) {
                    Icon(Icons.Rounded.CameraAlt,null);Spacer(Modifier.width(10.dp));Text(stringResource(R.string.scan_form))
                }
                OutlinedButton(onClick={ pickerSession=current.id;picker.launch("image/*") },modifier=Modifier.fillMaxWidth().padding(top=10.dp).height(56.dp).testTag("patient-upload")) {
                    Icon(Icons.Rounded.PhotoLibrary,null);Spacer(Modifier.width(10.dp));Text(stringResource(R.string.upload_image))
                }
                Text(stringResource(R.string.session_saved_forms,forms.size),style=MaterialTheme.typography.titleMedium,modifier=Modifier.padding(top=24.dp,bottom=12.dp))
                if(forms.isEmpty())Text(stringResource(R.string.no_patient_forms),color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
            items(forms,key={ it.id }) { form ->
                val locale=LocalConfiguration.current.locales[0]
                val date=remember(form.createdAt,locale) { DateFormat.getDateTimeInstance(DateFormat.MEDIUM,DateFormat.SHORT,locale).format(Date(form.createdAt)) }
                OutlinedCard(Modifier.fillMaxWidth().padding(bottom=8.dp).clickable { onRecord(form.id) }.testTag("patient-form-${form.id}")) {
                    Column(Modifier.padding(16.dp)) {
                        Text(FrenchFormTitles.forForm(form.formType),style=MaterialTheme.typography.bodyMedium)
                        Text(date,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.padding(top=5.dp))
                    }
                }
            }
        }
    }
}
