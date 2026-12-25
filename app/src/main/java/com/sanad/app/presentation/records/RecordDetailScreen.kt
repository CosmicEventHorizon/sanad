package com.sanad.app.presentation.records

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.presentation.components.*
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date

@Composable
fun RecordDetailScreen(id:String,viewModel:RecordsViewModel,onBack:()->Unit) {
    val record by viewModel.selected.collectAsStateWithLifecycle()
    var openedImage by rememberSaveable(id) { mutableStateOf<String?>(null) }
    val locale=currentUiLocale()
    LaunchedEffect(id) { viewModel.load(id) }
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().then(if(openedImage!=null)Modifier.clearAndSetSemantics {} else Modifier)) {
            val current=record
            if(current==null)ScreenHeader(R.string.record_details,onBack)
            else ScreenHeader(FrenchFormTitles.forForm(current.formType),onBack,
                remember(current.createdAt,locale) { DateFormat.getDateTimeInstance(DateFormat.MEDIUM,DateFormat.SHORT,locale).format(Date(current.createdAt)) })
            record?.let { item->
                val labels=formFieldLabels(item.formType)
                val values=remember(item.formType,item.fields,item.review) { com.sanad.app.domain.schema.SchemaFields.types.getValue(item.formType).keys.associateWith { "" }+item.displayFields }
                val flags=remember(item.formType,values) { com.sanad.app.infrastructure.ocr.FormFieldValidation.issues(item.formType,values).keys }
                val groups=remember(item.formType,values.keys) { FormFieldGroups.build(item.formType,values.keys) }
                var expanded by rememberSaveable(id) { mutableStateOf<String?>(null) }
                var collapseToken by rememberSaveable(id) { mutableStateOf(0) }
                val list=rememberLazyListState();val scope=rememberCoroutineScope();val focus=LocalFocusManager.current
                LazyColumn(Modifier.weight(1f),state=list) {
                    item("summary") {
                        PatientIdentity(item.patientName,item.patient.cin) {
                            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(5.dp)) {
                                Icon(if(item.reviewStatus)Icons.Outlined.CheckCircle else Icons.Outlined.WarningAmber,null,Modifier.size(18.dp),tint=MaterialTheme.colorScheme.primary)
                                Text(stringResource(if(item.reviewStatus)R.string.record_reviewed else R.string.needs_review),style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.primary)
                            }
                        }
                        HorizontalDivider()
                        RecordImagesSection(item.recordImages) { openedImage=it }
                    }
                    item("data-header") {
                        FormDataHeader { focus.clearFocus();expanded=null;collapseToken++;scope.launch { list.animateScrollToItem(0) } }
                    }
                    items(groups,key={it.id}) { group->
                        FormFieldGroupPanel(group,values,flags-item.review?.seenKeys.orEmpty(),labels,expanded==group.id,{expanded=if(expanded==group.id)null else group.id},collapseToken) { key->
                            Box(Modifier.fillMaxWidth().testTag("saved-field-$key").fieldSeen(key,key in flags && key !in item.review?.seenKeys.orEmpty(),{ viewModel.markFieldSeen(id,it) })) {
                            DetailRow(labels[key] ?: readableFieldLabel(key),values[key].orEmpty(),key in flags)
                            }
                        }
                    }
                }
            }
        }
        openedImage?.let { reference->RecordImageViewer(reference) { openedImage=null } }
    }
}

@Composable
private fun DetailRow(label:String,value:String,flagged:Boolean=false) {
    Column(Modifier.fillMaxWidth().padding(vertical=12.dp)) {
        Text(label,style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value.ifBlank { stringResource(R.string.unknown) },style=MaterialTheme.typography.bodyLarge,modifier=Modifier.padding(top=5.dp))
        if(flagged)Text(stringResource(R.string.review_unusual_value),style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.error)
    }
}
