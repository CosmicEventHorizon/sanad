package com.sanad.app.presentation.records

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.material3.TextButton
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.clearAndSetSemantics
import kotlinx.coroutines.launch
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.saveable.rememberSaveable
import com.sanad.app.presentation.components.FormFieldGroups
import com.sanad.app.presentation.components.FormFieldGroupPanel
import com.sanad.app.presentation.components.readableFieldLabel
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Wysiwyg
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.presentation.components.ScreenHeader
import com.sanad.app.presentation.components.FrenchFormTitles
import com.sanad.app.presentation.components.SectionTitle
import com.sanad.app.presentation.components.formFieldLabels

@Composable
fun RecordDetailScreen(id: String, viewModel: RecordsViewModel, onBack: () -> Unit) {
    val record by viewModel.selected.collectAsStateWithLifecycle()
    var openedImage by rememberSaveable(id) { mutableStateOf<String?>(null) }
    LaunchedEffect(id) { viewModel.load(id) }
    Box(Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().then(if(openedImage!=null)Modifier.clearAndSetSemantics {} else Modifier)) {
        Surface(shadowElevation = 1.dp) {
            val current=record
            if(current==null)ScreenHeader(R.string.record_details,onBack)
            else ScreenHeader(FrenchFormTitles.forForm(current.formType),onBack)
        }
        record?.let { item ->
            val labels=formFieldLabels(item.formType)
            val values=remember(item.formType,item.fields) { com.sanad.app.domain.schema.SchemaFields.types.getValue(item.formType).keys.associateWith { "" }+item.fields }
            val flags=remember(item.formType,values) { com.sanad.app.infrastructure.ocr.FormFieldValidation.issues(item.formType,values).keys }
            val groups=remember(item.formType,values.keys) { FormFieldGroups.build(item.formType,values.keys) }
            var expanded by rememberSaveable(id) { mutableStateOf<String?>(null) }
            var collapseToken by rememberSaveable(id) { mutableStateOf(0) }
            val list=rememberLazyListState();val scope=rememberCoroutineScope();val focus=LocalFocusManager.current
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.End) {
                TextButton(onClick={ focus.clearFocus();expanded=null;collapseToken++;scope.launch { list.animateScrollToItem(0) } },modifier=Modifier.testTag("collapse-all")) { Text(stringResource(R.string.collapse_all)) }
            }
            LazyColumn(Modifier.weight(1f).padding(horizontal=20.dp),state=list,contentPadding=androidx.compose.foundation.layout.PaddingValues(vertical=20.dp)) {
                item(key="summary") {
                Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                    Column(Modifier.padding(20.dp)) {
                        Text(item.patientName, style = MaterialTheme.typography.headlineMedium, color = MaterialTheme.colorScheme.onPrimaryContainer)
                        Text("${stringResource(R.string.patient_cin)}: ${item.patient.cin}", style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onPrimaryContainer)
                        Row(Modifier.padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Icon(if(item.reviewStatus) Icons.Rounded.CheckCircle else Icons.Rounded.WarningAmber, null, tint = MaterialTheme.colorScheme.primary)
                            Text(stringResource(if(item.reviewStatus) R.string.record_reviewed else R.string.needs_review), modifier = Modifier.padding(start = 8.dp), color = MaterialTheme.colorScheme.primary)
                        }
                    }
                }
                Spacer(Modifier.height(24.dp))
                RecordImagesSection(item.recordImages) { openedImage=it }
                }
                items(groups,key={ it.id }) { group ->
                    FormFieldGroupPanel(group,values,flags,labels,expanded==group.id,{ expanded=if(expanded==group.id)null else group.id },collapseToken=collapseToken) { key ->
                        DetailRow(labels[key] ?: readableFieldLabel(key),values[key].orEmpty(),key in flags)
                    }
                }

            }
        }
    }
    openedImage?.let { reference -> RecordImageViewer(reference) { openedImage=null } }
    }
}

@Composable
private fun DetailRow(label: String, value: String, flagged: Boolean = false) {
    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
        Text(label,style=MaterialTheme.typography.titleSmall,modifier=Modifier.padding(bottom=5.dp))
        Text(value.ifBlank { stringResource(R.string.unknown) }, style = MaterialTheme.typography.bodyLarge)
        if(flagged)Text(stringResource(R.string.review_unusual_value),style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.error)
    }
}
