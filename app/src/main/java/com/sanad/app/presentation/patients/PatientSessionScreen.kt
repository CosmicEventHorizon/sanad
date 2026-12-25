package com.sanad.app.presentation.patients

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Folder
import androidx.compose.material.icons.outlined.FolderOpen
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.PhotoLibrary
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.domain.schema.FormType
import com.sanad.app.presentation.components.*
import java.text.DateFormat
import java.util.Date
import java.util.Locale

/** The only screen that offers camera capture or image import. */
@Composable
fun PatientSessionScreen(viewModel:PatientSessionViewModel,onBack:()->Unit,onScan:(String)->Unit,onUpload:(String,String)->Unit,onRecord:(String)->Unit) {
    val session by viewModel.active.collectAsStateWithLifecycle()
    val forms by viewModel.savedForms.collectAsStateWithLifecycle()
    var pickerSession by rememberSaveable { mutableStateOf<String?>(null) }
    var expanded by rememberSaveable(session?.id) { mutableStateOf<String?>(null) }
    val locale=currentUiLocale()
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri->
        val id=pickerSession;pickerSession=null
        if(uri!=null && id!=null && viewModel.active.value?.id==id)onUpload(uri.toString(),id)
    }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(R.string.patient_dossier,onBack)
        val current=session
        if(current!=null) {
            LazyColumn(Modifier.weight(1f)) {
                item("patient") {
                    PatientIdentity(current.patient.fullName,current.patient.cin,current.patient.dateOfBirth)
                    HorizontalDivider()
                    Row(Modifier.fillMaxWidth().padding(20.dp),verticalAlignment=Alignment.CenterVertically) {
                        Text(stringResource(R.string.form_list_title),style=MaterialTheme.typography.titleLarge,modifier=Modifier.weight(1f))
                        Text(pluralStringResource(R.plurals.form_count,forms.size,forms.size),style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                FormType.entries.forEach { type->
                    val records=forms.filter { it.formType==type.name };val open=expanded==type.name
                    item("folder-${type.name}") {
                        val color=if(records.isEmpty())MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface
                        Row(Modifier.fillMaxWidth().heightIn(min=48.dp).clickable(enabled=records.isNotEmpty()) { expanded=if(open)null else type.name }
                            .padding(horizontal=20.dp,vertical=12.dp).testTag("patient-folder-${type.name}"),
                            verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                            Icon(if(open)Icons.Outlined.FolderOpen else Icons.Outlined.Folder,null,Modifier.size(22.dp),tint=if(records.isEmpty())color else MaterialTheme.colorScheme.primary)
                            Text(FrenchFormTitles.folder(type.name),
                                style=MaterialTheme.typography.bodyMedium,color=color,modifier=Modifier.weight(1f))
                            Text(records.size.toString(),style=MaterialTheme.typography.bodyMedium,color=if(records.isEmpty())color else MaterialTheme.colorScheme.primary)
                            Icon(if(open)Icons.Rounded.ExpandMore else Icons.Rounded.ChevronRight,null,Modifier.size(20.dp),tint=color)
                        }
                        HorizontalDivider()
                    }
                    if(open)records.forEach { record->
                        item(record.id) {
                            val date=remember(record.createdAt,locale) { DateFormat.getDateTimeInstance(DateFormat.MEDIUM,DateFormat.SHORT,locale).format(Date(record.createdAt)) }
                            Surface(color=MaterialTheme.colorScheme.surfaceVariant) {
                                Row(Modifier.fillMaxWidth().clickable { onRecord(record.id) }.padding(start=44.dp,end=20.dp,top=20.dp,bottom=20.dp).testTag("patient-form-${record.id}"),
                                    verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                                    Icon(Icons.Outlined.Description,null,Modifier.size(22.dp),tint=MaterialTheme.colorScheme.primary)
                                    Text(date,style=MaterialTheme.typography.bodyMedium,modifier=Modifier.weight(1f))
                                    Icon(Icons.Rounded.ChevronRight,null,Modifier.size(20.dp),tint=MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                            }
                            HorizontalDivider()
                        }
                    }
                }
            }
            ActionFooter {
                Button(onClick={onScan(current.id)},modifier=Modifier.fillMaxWidth().height(50.dp).testTag("patient-scan"),shape=RoundedCornerShape(5.dp)) {
                    Icon(Icons.Outlined.CameraAlt,null,Modifier.size(22.dp));Spacer(Modifier.width(12.dp));Text(stringResource(R.string.scan_form))
                }
                OutlinedButton(onClick={pickerSession=current.id;picker.launch("image/*")},modifier=Modifier.fillMaxWidth().height(50.dp).testTag("patient-upload"),shape=RoundedCornerShape(5.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outline)) {
                    Icon(Icons.Outlined.PhotoLibrary,null,Modifier.size(22.dp));Spacer(Modifier.width(12.dp));Text(stringResource(R.string.upload_image))
                }
            }
        }
    }
}
