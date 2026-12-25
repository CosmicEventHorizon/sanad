package com.sanad.app.presentation.review

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.testTag
import kotlinx.coroutines.launch
import com.sanad.app.presentation.components.CollapsibleFieldCard
import com.sanad.app.presentation.components.FormFieldGroups
import com.sanad.app.presentation.components.FormFieldGroupPanel
import com.sanad.app.presentation.components.readableFieldLabel
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Wysiwyg
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.TextButton
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import androidx.annotation.StringRes
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.presentation.components.ScreenHeader
import com.sanad.app.presentation.components.FrenchFormTitles
import com.sanad.app.presentation.components.SectionTitle
import com.sanad.app.presentation.components.formFieldLabels
import com.sanad.app.presentation.components.formFieldPresentation
import com.sanad.app.presentation.components.ParsedDateField
import com.sanad.app.presentation.components.ParsedFieldHeader
import com.sanad.app.infrastructure.ocr.FormFieldValidation
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import com.sanad.app.presentation.theme.WarmAmber
import androidx.compose.ui.focus.onFocusChanged

@Composable
fun ReviewScreen(viewModel: ReviewViewModel, onBack: () -> Unit, onSaved: (String) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    LaunchedEffect(state.savedRecordId) { state.savedRecordId?.let(onSaved) }
    val draft = state.draft
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).imePadding()) {
        Surface(shadowElevation = 1.dp) {
            if(draft==null)ScreenHeader(R.string.review_title,onBack)
            else ScreenHeader(FrenchFormTitles.forForm(draft.formType),onBack)
        }
        if (draft == null) {
            Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                Text(stringResource(R.string.processing_failed))
            }
        } else {
            val labels=formFieldLabels(draft.formType)
            val presentation=formFieldPresentation(draft.formType)
            val issues=remember(draft.formType,draft.formFields) { FormFieldValidation.issues(draft.formType,draft.formFields) }
            val types=com.sanad.app.domain.schema.SchemaFields.types[draft.formType].orEmpty()
            val groups=remember(draft.formType,draft.formFields.keys) { FormFieldGroups.build(draft.formType,draft.formFields.keys) }
            var expanded by rememberSaveable(draft.sourceImageUri,draft.formType) { mutableStateOf<String?>(if(state.patientLocked)null else "patient") }
            val list=rememberLazyListState()
            val scope=rememberCoroutineScope()
            val focus=LocalFocusManager.current
            var collapseToken by rememberSaveable(draft.sourceImageUri,draft.formType) { mutableStateOf(0) }
            if(draft.formTypeNeedsReview || draft.pageAlignmentNeedsReview) {
                Surface(color=WarmAmber.copy(alpha=.12f),shape=RoundedCornerShape(12.dp),
                    modifier=Modifier.fillMaxWidth().padding(horizontal=20.dp,vertical=8.dp).testTag("scan-review-notice")) {
                    Column(Modifier.padding(12.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
                        if(draft.formTypeNeedsReview)Text(stringResource(R.string.review_form_type_uncertain),style=MaterialTheme.typography.bodyMedium)
                        if(draft.pageAlignmentNeedsReview)Text(stringResource(R.string.review_page_alignment_uncertain),style=MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.End) {
                TextButton(onClick={ focus.clearFocus();expanded=null;collapseToken++;scope.launch { list.animateScrollToItem(0) } },modifier=Modifier.testTag("collapse-all")) { Text(stringResource(R.string.collapse_all)) }
            }
            LaunchedEffect(state.error) {
                val error=state.error ?: return@LaunchedEffect
                if(draft.cin.isBlank() || error.contains("date_of_birth")) {
                    expanded="patient";list.animateScrollToItem(0)
                } else {
                    groups.indexOfFirst { group -> group.allKeys.any { error.contains(it) } }.takeIf { it>=0 }?.let { index ->
                        expanded=groups[index].id;list.animateScrollToItem(index+1)
                    }
                }
            }
            LazyColumn(Modifier.weight(1f).padding(horizontal=20.dp).testTag("review-list"),state=list,contentPadding=androidx.compose.foundation.layout.PaddingValues(vertical=16.dp)) {
                item(key="patient") {
                    val patientValues=listOf(draft.cin,draft.firstName,draft.lastName,draft.dateOfBirth)
                    val patientName=listOf(draft.firstName,draft.lastName).filter { it.isNotBlank() }.joinToString(" ").ifBlank { draft.cin }
                    CollapsibleFieldCard("patient",if(state.patientLocked)patientName else stringResource(R.string.patient_details),if(state.patientLocked)"${stringResource(R.string.patient_cin)}: ${draft.cin}" else stringResource(R.string.review_filled_count,patientValues.count { it.isNotBlank() },4),expanded=="patient",{
                        expanded=if(expanded=="patient")null else "patient"
                        if(expanded!=null)scope.launch { list.animateScrollToItem(0) }
                    },preview=if(state.patientLocked)"" else listOf(draft.cin,patientName).filter { it.isNotBlank() }.joinToString(" · "),attention=when { state.patientCinMismatch->stringResource(R.string.session_cin_mismatch);draft.cin.isBlank()->stringResource(R.string.review_cin_required);else->null }) {
                        if(state.patientLocked) {
                            Text(patientName,style=MaterialTheme.typography.titleMedium)
                            Text("${stringResource(R.string.patient_cin)}: ${draft.cin}",modifier=Modifier.padding(vertical=8.dp))
                            if(draft.dateOfBirth.isNotBlank())Text("${stringResource(R.string.date_of_birth)}: ${draft.dateOfBirth}")
                        } else {
                        ReviewField("cin",draft.cin,R.string.patient_cin,draft,viewModel::update,onCommit=viewModel::normalize)
                        ReviewField("first_name",draft.firstName,R.string.patient_first_name,draft,viewModel::update,onCommit=viewModel::normalize)
                        ReviewField("last_name",draft.lastName,R.string.patient_last_name,draft,viewModel::update,onCommit=viewModel::normalize)
                        ParsedDateField("review-field-date_of_birth",stringResource(R.string.date_of_birth),draft.date("date_of_birth"),
                            { part,text->viewModel.updateDatePart("date_of_birth",part,text) })
                        }
                    }
                }
                itemsIndexed(groups,key={ _,group -> group.id }) { index,group ->
                    FormFieldGroupPanel(group,draft.formFields,draft.lowConfidenceKeys,labels,expanded==group.id,{
                        expanded=if(expanded==group.id)null else group.id
                        if(expanded!=null)scope.launch { list.animateScrollToItem(index+1) }
                    },collapseToken=collapseToken) { key ->
                        val value=draft.formFields[key].orEmpty()
                        if(types[key]=="BOOLEAN") {
                            Row(Modifier.fillMaxWidth().padding(vertical=6.dp),verticalAlignment=Alignment.CenterVertically) {
                                androidx.compose.material3.TriStateCheckbox(
                                    state=when(value) { "true"->androidx.compose.ui.state.ToggleableState.On;"false"->androidx.compose.ui.state.ToggleableState.Off;else->androidx.compose.ui.state.ToggleableState.Indeterminate },
                                    onClick={ viewModel.update(key,when(value) { "true"->"false";"false"->"";else->"true" }) },
                                    modifier=Modifier.testTag("review-field-$key"),
                                )
                                Text(labels[key] ?: readableFieldLabel(key),modifier=Modifier.weight(1f))
                                if(key in draft.lowConfidenceKeys && value.isNotBlank())Icon(Icons.Rounded.WarningAmber,stringResource(R.string.needs_review),Modifier.height(18.dp),tint=WarmAmber)
                            }
                        } else if(types[key]=="DATE")ParsedDateField("review-field-$key",labels[key] ?: readableFieldLabel(key),draft.date(key),
                            { part,text->viewModel.updateDatePart(key,part,text) },original=draft.originalReadings[key].orEmpty())
                        else ReviewField(key,value,R.string.form_type,draft,viewModel::update,
                            labelText=labels[key] ?: readableFieldLabel(key),
                            keyboardType=when(types[key]) { "INTEGER"->KeyboardType.Number;"REAL"->KeyboardType.Decimal;else->KeyboardType.Text },
                            hint=presentation[key]?.hint.orEmpty(),
                            captureSupported=presentation[key]?.captureSupported ?: true,issues=issues[key].orEmpty(),onCommit=viewModel::normalize)
                    }
                }
            }
            Surface(shadowElevation = 8.dp) {
                Column {
                state.error?.let { Text(it,color=MaterialTheme.colorScheme.error,modifier=Modifier.fillMaxWidth().padding(horizontal=20.dp,vertical=8.dp).testTag("review-error")) }
                Button(
                    onClick = viewModel::save,
                    enabled = !state.saving,
                    modifier = Modifier.fillMaxWidth().padding(20.dp).height(56.dp).navigationBarsPadding(),
                    shape = RoundedCornerShape(16.dp),
                ) {
                    if (state.saving) CircularProgressIndicator(Modifier.height(22.dp), strokeWidth = 2.dp, color = Color.White)
                    else Text(stringResource(R.string.save_record))
                }
                }
            }
        }
    }
}

@Composable
private fun ReviewField(
    key: String,
    value: String,
    label: Int,
    draft: RecordDraft,
    onValue: (String, String) -> Unit,
    keyboardType: KeyboardType = KeyboardType.Text,
    minLines: Int = 1,
    labelText: String? = null,
    hint: String = "",
    captureSupported: Boolean = true,
    issues: List<String> = emptyList(),
    onCommit: (String)->Unit = {},
) {
    val flagged = value.isNotBlank() && key in draft.lowConfidenceKeys
    val displayLabel=labelText ?: stringResource(label)
    var wasFocused by remember(key) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(bottom = 14.dp)) {
        Box(Modifier.testTag("review-label-$key")) { ParsedFieldHeader(displayLabel,draft.originalReadings[key].orEmpty(),value) }
        OutlinedTextField(
            value = value,
            onValueChange = { onValue(key, it) },
            modifier = Modifier.fillMaxWidth().semantics { contentDescription=displayLabel }.testTag("review-field-$key")
                .onFocusChanged { state->val lost=wasFocused && !state.isFocused;wasFocused=state.isFocused;if(lost)onCommit(key) },
            shape = RoundedCornerShape(14.dp),
            minLines = minLines,
            keyboardOptions = KeyboardOptions(keyboardType = keyboardType),
            colors = if (flagged) OutlinedTextFieldDefaults.colors(
                focusedBorderColor = WarmAmber,
                unfocusedBorderColor = WarmAmber,
                focusedLabelColor = MaterialTheme.colorScheme.onSurface,
            ) else OutlinedTextFieldDefaults.colors(),
        )
        if(hint.isNotBlank())Text(hint,style=MaterialTheme.typography.bodySmall,modifier=Modifier.padding(top=5.dp),color=MaterialTheme.colorScheme.onSurfaceVariant)
        if(!captureSupported && value.isBlank())Text(stringResource(R.string.review_manual_capture),style=MaterialTheme.typography.bodySmall,modifier=Modifier.padding(top=5.dp),color=MaterialTheme.colorScheme.onSurfaceVariant)
        if (flagged) {
            Row(Modifier.padding(start = 4.dp, top = 5.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Icon(Icons.Rounded.WarningAmber, null, tint = WarmAmber, modifier = Modifier.height(16.dp))
                val message=when {
                    issues.any { it=="SYSTOLIC_NOT_GREATER_THAN_DIASTOLIC" } -> R.string.review_pressure_order
                    issues.any { it=="PARITY_EXCEEDS_GRAVIDITY" } -> R.string.review_parity_order
                    issues.any { it.startsWith("INVALID") || it=="INTEGER_REQUIRED" || it=="UNKNOWN_OR_WRONG_UNIT" } -> R.string.review_invalid_value
                    issues.any { it.startsWith("OUTSIDE") } -> R.string.review_unusual_value
                    else -> R.string.needs_review
                }
                Text(stringResource(message), style = MaterialTheme.typography.labelLarge, color = Color(0xFF8B5B00))
            }
        }
    }
}
