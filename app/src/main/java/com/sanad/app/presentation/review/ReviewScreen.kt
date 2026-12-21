package com.sanad.app.presentation.review

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Wysiwyg
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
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
import com.sanad.app.presentation.components.SectionTitle
import com.sanad.app.presentation.components.formFieldLabels
import com.sanad.app.presentation.theme.WarmAmber

@Composable
fun ReviewScreen(viewModel: ReviewViewModel, onBack: () -> Unit, onSaved: (String) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    LaunchedEffect(state.savedRecordId) { state.savedRecordId?.let(onSaved) }
    val draft = state.draft
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).imePadding()) {
        Surface(shadowElevation = 1.dp) { ScreenHeader(R.string.review_title, onBack) }
        if (draft == null) {
            Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                Text(stringResource(R.string.processing_failed))
            }
        } else {
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
                Spacer(Modifier.height(20.dp))
                Text(stringResource(R.string.review_subtitle), style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(24.dp))
                SectionTitle(stringResource(R.string.patient_details), Icons.Rounded.Person)
                ReviewField("cin", draft.cin, R.string.patient_cin, draft, viewModel::update)
                ReviewField("first_name", draft.firstName, R.string.patient_first_name, draft, viewModel::update)
                ReviewField("last_name", draft.lastName, R.string.patient_last_name, draft, viewModel::update)
                ReviewField("date_of_birth", draft.dateOfBirth, R.string.date_of_birth, draft, viewModel::update)
                SectionTitle(draft.formType, Icons.Rounded.Person)
                val labels = formFieldLabels(draft.formType)
                val types = com.sanad.app.domain.schema.SchemaFields.types[draft.formType].orEmpty()
                draft.formFields.forEach { (key,value) ->
                    if (key != "cin") {
                        if (key.endsWith(".visit_number") || key.endsWith(".delivery_number") || key.endsWith(".anomaly_type")) {
                            Text("${labels[key] ?: key}: $value", modifier=Modifier.padding(vertical=8.dp))
                        } else if (types[key] == "BOOLEAN") {
                            Row(Modifier.fillMaxWidth().padding(vertical=6.dp),verticalAlignment=Alignment.CenterVertically) {
                                androidx.compose.material3.TriStateCheckbox(
                                    state=when(value) { "true" -> androidx.compose.ui.state.ToggleableState.On; "false" -> androidx.compose.ui.state.ToggleableState.Off; else -> androidx.compose.ui.state.ToggleableState.Indeterminate },
                                    onClick={ viewModel.update(key,when(value) { "true" -> "false"; "false" -> ""; else -> "true" }) },
                                )
                                Text(labels[key] ?: key)
                            }
                        } else ReviewField(key,value,R.string.form_type,draft,viewModel::update,labelText=labels[key] ?: key)
                    }
                }
                state.error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
                Spacer(Modifier.height(24.dp))
            }
            Surface(shadowElevation = 8.dp) {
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
) {
    val flagged = key in draft.lowConfidenceKeys
    Column(Modifier.fillMaxWidth().padding(bottom = 14.dp)) {
        OutlinedTextField(
            value = value,
            onValueChange = { onValue(key, it) },
            label = { Text(labelText ?: stringResource(label)) },
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(14.dp),
            minLines = minLines,
            keyboardOptions = KeyboardOptions(keyboardType = keyboardType),
            colors = if (flagged) OutlinedTextFieldDefaults.colors(
                focusedBorderColor = WarmAmber,
                unfocusedBorderColor = WarmAmber,
                focusedLabelColor = MaterialTheme.colorScheme.onSurface,
            ) else OutlinedTextFieldDefaults.colors(),
        )
        if (flagged) {
            Row(Modifier.padding(start = 4.dp, top = 5.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Icon(Icons.Rounded.WarningAmber, null, tint = WarmAmber, modifier = Modifier.height(16.dp))
                Text(stringResource(R.string.needs_review), style = MaterialTheme.typography.labelLarge, color = Color(0xFF8B5B00))
            }
        }
    }
}
