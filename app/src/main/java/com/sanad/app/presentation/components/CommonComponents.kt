package com.sanad.app.presentation.components

import androidx.annotation.StringRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.CloudQueue
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.sanad.app.R
import java.text.DateFormat
import java.util.Date
import java.util.Locale

@Composable
fun SanadBrand(modifier:Modifier=Modifier,compact:Boolean=false) {
    Row(modifier,verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        Image(painterResource(R.drawable.day1_mark),"Day1",Modifier.size(width=72.dp,height=40.dp),contentScale=ContentScale.Crop)
        VerticalDivider(Modifier.height(24.dp))
        Text("SANAD",style=MaterialTheme.typography.bodyLarge)
    }
}

@Composable
fun LastSyncBadge(lastSyncedAt:Long?) {
    val locale=currentUiLocale()
    val date=remember(lastSyncedAt,locale) { lastSyncedAt?.let { DateFormat.getDateTimeInstance(DateFormat.MEDIUM,DateFormat.SHORT,locale).format(Date(it)) } }
    Row(Modifier.padding(vertical=14.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(9.dp)) {
        Icon(if(date==null)Icons.Outlined.CloudQueue else Icons.Outlined.CheckCircle,null,Modifier.size(18.dp),tint=MaterialTheme.colorScheme.primary)
        Text(if(date==null)stringResource(R.string.not_synced_yet) else stringResource(R.string.last_synced_at,date),
            style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.testTag("last-synced"))
    }
}

@Composable
fun currentUiLocale():Locale = androidx.appcompat.app.AppCompatDelegate.getApplicationLocales().get(0)
    ?: LocalConfiguration.current.locales[0]

@Composable
fun ScreenHeader(@StringRes title:Int,onBack:()->Unit,trailing:@Composable ()->Unit={}) {
    Column {
        Row(Modifier.fillMaxWidth().heightIn(min=64.dp).padding(end=16.dp),verticalAlignment=Alignment.CenterVertically) {
            IconButton(onClick=onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack,stringResource(R.string.back)) }
            Text(stringResource(title),style=MaterialTheme.typography.titleLarge,modifier=Modifier.weight(1f));trailing()
        }
        HorizontalDivider()
    }
}

@Composable
fun ScreenHeader(title:String,onBack:()->Unit,subtitle:String="") {
    Column {
        Row(Modifier.fillMaxWidth().heightIn(min=64.dp).padding(top=12.dp,bottom=12.dp,end=20.dp),verticalAlignment=Alignment.CenterVertically) {
            IconButton(onClick=onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack,stringResource(R.string.back)) }
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(5.dp)) {
                Text(title.lowercase(Locale.FRENCH).replaceFirstChar { it.titlecase(Locale.FRENCH) },style=MaterialTheme.typography.titleMedium)
                if(subtitle.isNotBlank())Text(subtitle,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        HorizontalDivider()
    }
}

@Composable
fun PatientIdentity(name:String,cin:String,dateOfBirth:String="",modifier:Modifier=Modifier,trailing:@Composable ()->Unit={}) {
    Row(modifier.fillMaxWidth().padding(horizontal=20.dp,vertical=16.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        Surface(shape=RoundedCornerShape(8.dp),color=MaterialTheme.colorScheme.primaryContainer) {
            Icon(Icons.Outlined.Person,null,Modifier.padding(10.dp).size(26.dp),tint=MaterialTheme.colorScheme.primary)
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)) {
            Text(name.ifBlank { cin },style=MaterialTheme.typography.titleLarge,modifier=Modifier.testTag("active-patient-name"))
            Text("${stringResource(R.string.patient_cin)} : $cin",style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.testTag("active-patient-cin"))
            if(dateOfBirth.isNotBlank())Text(dateOfBirth,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
        trailing()
    }
}

@Composable
fun ActionFooter(content:@Composable ColumnScope.()->Unit) {
    Surface(color=MaterialTheme.colorScheme.surface) {
        Column {
            HorizontalDivider()
            Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(20.dp),verticalArrangement=Arrangement.spacedBy(10.dp),content=content)
        }
    }
}

@Composable
fun FormDataHeader(onCollapse:()->Unit) {
    Surface(color=MaterialTheme.colorScheme.surfaceVariant) {
        Row(Modifier.fillMaxWidth().padding(start=20.dp,end=10.dp).heightIn(min=54.dp),verticalAlignment=Alignment.CenterVertically) {
            Text(stringResource(R.string.form_data),style=MaterialTheme.typography.titleMedium,modifier=Modifier.weight(1f))
            TextButton(onClick=onCollapse,modifier=Modifier.testTag("collapse-all")) { Text(stringResource(R.string.collapse_all)) }
        }
    }
}

@Composable
fun SectionTitle(text:String,icon:ImageVector?=null) {
    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
        if(icon!=null)Icon(icon,null,Modifier.size(20.dp),tint=MaterialTheme.colorScheme.primary)
        Text(text,style=MaterialTheme.typography.titleMedium)
    }
    Spacer(Modifier.height(10.dp))
}
