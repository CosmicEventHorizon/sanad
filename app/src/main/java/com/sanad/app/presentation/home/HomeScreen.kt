package com.sanad.app.presentation.home

import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.BorderStroke
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.PeopleOutline
import androidx.compose.material.icons.rounded.ExpandMore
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
import com.sanad.app.presentation.components.ActionFooter
import com.sanad.app.presentation.components.ParsedFieldHeader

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
        Row(Modifier.fillMaxWidth().padding(horizontal=20.dp,vertical=12.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween) {
            SanadBrand(compact=true);LanguageToggle()
        }
        HorizontalDivider()
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp)) {
            LastSyncBadge(lastSync)
            Spacer(Modifier.height(12.dp))
            Text(stringResource(R.string.patient_details),style=MaterialTheme.typography.headlineSmall,modifier=Modifier.padding(bottom=16.dp))
            listOf("cin" to R.string.patient_cin,"first_name" to R.string.patient_first_name,"last_name" to R.string.patient_last_name,"date_of_birth" to R.string.date_of_birth).forEach { (key,label) ->
                val value=when(key) { "cin"->entry.cin;"first_name"->entry.firstName;"last_name"->entry.lastName;else->entry.dateOfBirth }
                if(key=="date_of_birth")ParsedDateField("patient-entry-$key",stringResource(label),entry.date,
                    { part,text->viewModel.updateDatePart(part,text) },enabled=!entry.busy)
                else Column(Modifier.padding(bottom=14.dp)) {
                    ParsedFieldHeader(stringResource(label)+(if(key=="cin")" *" else ""))
                    OutlinedTextField(value,{ viewModel.update(key,it) },singleLine=true,enabled=!entry.busy,
                        modifier=Modifier.fillMaxWidth().testTag("patient-entry-$key"),shape=RoundedCornerShape(5.dp))
                }
            }
        }
        ActionFooter {
            entry.error?.let { Text(stringResource(it),color=MaterialTheme.colorScheme.error,modifier=Modifier.padding(horizontal=20.dp,vertical=8.dp).testTag("patient-entry-error")) }
            Button(onClick={ viewModel.begin(onOpened) },enabled=!entry.busy,modifier=Modifier.fillMaxWidth().height(50.dp).testTag("patient-begin"),shape=RoundedCornerShape(5.dp)) {
                if(entry.busy)CircularProgressIndicator(Modifier.size(20.dp),strokeWidth=2.dp) else Text(stringResource(R.string.open_patient))
            }
            OutlinedButton(onClick=onSavedPatients,modifier=Modifier.fillMaxWidth().height(50.dp).testTag("saved-patients"),shape=RoundedCornerShape(5.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outline)) {
                Icon(Icons.Outlined.PeopleOutline,null,Modifier.size(20.dp));Spacer(Modifier.width(10.dp));Text(stringResource(R.string.view_saved_patients))
            }
        }
    }
}

@Composable
private fun LanguageToggle() {
    val current = AppCompatDelegate.getApplicationLocales().get(0)?.language ?: java.util.Locale.getDefault().language
    var expanded by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick={expanded=true},modifier=Modifier.testTag("language-menu")) {
            Text(if(current=="fr")"FR" else "EN",color=MaterialTheme.colorScheme.onSurfaceVariant)
            Icon(Icons.Rounded.ExpandMore,null,Modifier.size(18.dp),tint=MaterialTheme.colorScheme.onSurfaceVariant)
        }
        DropdownMenu(expanded,{expanded=false}) {
            listOf("en" to R.string.english,"fr" to R.string.french).forEach { (code,label)->
                DropdownMenuItem(text={Text(stringResource(label))},modifier=Modifier.testTag("language-$code"),onClick={expanded=false;AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(code))})
            }
        }
    }
}
