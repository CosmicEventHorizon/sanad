package com.sanad.app.presentation.home

import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.os.LocaleListCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.R
import com.sanad.app.presentation.components.SanadBrand
import com.sanad.app.presentation.components.LastSyncBadge
import com.sanad.app.presentation.patients.PatientSessionViewModel
import com.sanad.app.presentation.components.ParsedDateField

@Composable
fun HomeScreen(viewModel: PatientSessionViewModel,onOpened: ()->Unit,onSavedPatients: ()->Unit) {
    val entry by viewModel.entry.collectAsStateWithLifecycle()
    val lastSync by viewModel.lastSyncedAt.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) {
        viewModel.finish()
        while(true) {
            com.sanad.runtime.HostUpdates.checkWhileIdle?.invoke()
            kotlinx.coroutines.delay(15*60*1000L)
        }
    }
    Column(Modifier.fillMaxSize().imePadding()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp)) {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween) {
                SanadBrand(compact=true);LanguageToggle()
            }
            Spacer(Modifier.height(16.dp))
            LastSyncBadge(lastSync)
            OutlinedButton(onClick=onSavedPatients,modifier=Modifier.fillMaxWidth().padding(top=16.dp,bottom=20.dp).testTag("saved-patients")) {
                Text(stringResource(R.string.view_saved_patients))
            }
            Text(stringResource(R.string.patient_details),style=MaterialTheme.typography.headlineSmall,modifier=Modifier.padding(bottom=16.dp))
            listOf("cin" to R.string.patient_cin,"first_name" to R.string.patient_first_name,"last_name" to R.string.patient_last_name,"date_of_birth" to R.string.date_of_birth).forEach { (key,label) ->
                val value=when(key) { "cin"->entry.cin;"first_name"->entry.firstName;"last_name"->entry.lastName;else->entry.dateOfBirth }
                if(key=="date_of_birth")ParsedDateField("patient-entry-$key",stringResource(label),entry.date,
                    { part,text->viewModel.updateDatePart(part,text) },enabled=!entry.busy)
                else OutlinedTextField(value,{ viewModel.update(key,it) },label={ Text(stringResource(label)+(if(key=="cin")" *" else "")) },singleLine=true,enabled=!entry.busy,
                    modifier=Modifier.fillMaxWidth().padding(bottom=12.dp).testTag("patient-entry-$key"))
            }
        }
        Surface(shadowElevation=6.dp) {
            Column {
            entry.error?.let { Text(stringResource(it),color=MaterialTheme.colorScheme.error,modifier=Modifier.padding(horizontal=20.dp,vertical=8.dp).testTag("patient-entry-error")) }
            Button(onClick={ viewModel.begin(onOpened) },enabled=!entry.busy,modifier=Modifier.fillMaxWidth().padding(20.dp).navigationBarsPadding().height(56.dp).testTag("patient-begin")) {
                if(entry.busy)CircularProgressIndicator(Modifier.size(20.dp),strokeWidth=2.dp) else Text(stringResource(R.string.open_patient))
            }
            }
        }
    }
}

@Composable
private fun LanguageToggle() {
    val current = AppCompatDelegate.getApplicationLocales().get(0)?.language ?: java.util.Locale.getDefault().language
    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        Row(Modifier.padding(3.dp)) {
            listOf("en" to R.string.english, "fr" to R.string.french).forEach { (code, label) ->
                val active = current == code
                Surface(
                    modifier = Modifier.clickable { AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(code)) },
                    color = if (active) MaterialTheme.colorScheme.surface else Color.Transparent,
                    shape = RoundedCornerShape(9.dp),
                    tonalElevation = if (active) 2.dp else 0.dp,
                ) { Text(stringResource(label), style = MaterialTheme.typography.labelLarge, color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 10.dp, vertical = 7.dp)) }
            }
        }
    }
}
