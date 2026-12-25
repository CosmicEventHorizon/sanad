package com.sanad.app.presentation.components

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.sanad.app.R
import com.sanad.app.domain.model.DatePart
import com.sanad.app.domain.model.DatePartProblem
import com.sanad.app.domain.model.DateParts
import com.sanad.app.presentation.theme.WarmAmber

@Composable
fun ParsedFieldHeader(label:String,original:String="",value:String="") {
    var showOriginal by remember(original) { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
        Text(label,style=MaterialTheme.typography.bodyLarge,fontWeight=FontWeight.SemiBold,
            modifier=Modifier.weight(1f).padding(bottom=7.dp))
        if(original.isNotBlank() && original!=value)IconButton(onClick={showOriginal=true},modifier=Modifier.size(36.dp)) {
            Icon(Icons.Outlined.Info,stringResource(R.string.original_reading),Modifier.size(18.dp))
        }
    }
    if(showOriginal)AlertDialog(onDismissRequest={showOriginal=false},title={Text(stringResource(R.string.original_reading))},
        text={Text(original)},confirmButton={TextButton(onClick={showOriginal=false}){Text(stringResource(R.string.close_image))}})
}

/** All-blank dates are optional. Partial dates flag only missing/invalid components. */
@Composable
fun ParsedDateField(
    id:String,label:String,parts:DateParts,onChange:(DatePart,String)->Unit,
    modifier:Modifier=Modifier,enabled:Boolean=true,original:String="",hint:String="",
) {
    val problems=parts.problems()
    Column(modifier.fillMaxWidth().padding(bottom=14.dp).testTag(id)) {
        ParsedFieldHeader(label,original,parts.value())
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)) {
            for(part in DatePart.entries) {
                val name=stringResource(when(part) { DatePart.DAY->R.string.date_day;DatePart.MONTH->R.string.date_month;DatePart.YEAR->R.string.date_year })
                val text=when(part) { DatePart.DAY->parts.day;DatePart.MONTH->parts.month;DatePart.YEAR->parts.year }
                val problem=problems[part]
                Column(Modifier.weight(if(part==DatePart.YEAR)1.3f else 1f)) {
                    Text(name,style=MaterialTheme.typography.labelMedium,modifier=Modifier.padding(bottom=4.dp))
                    OutlinedTextField(text,{onChange(part,it)},singleLine=true,enabled=enabled,isError=problem!=null,
                        keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Number),
                        modifier=Modifier.fillMaxWidth().testTag("$id.${part.name.lowercase()}")
                            .semantics { contentDescription="$label: $name" },
                        colors=OutlinedTextFieldDefaults.colors(errorBorderColor=WarmAmber,errorCursorColor=WarmAmber,
                            errorSupportingTextColor=MaterialTheme.colorScheme.onSurfaceVariant))
                    if(problem!=null)Text(stringResource(when {
                        problem==DatePartProblem.MISSING -> R.string.date_component_missing
                        part==DatePart.YEAR -> R.string.date_year_invalid
                        else -> R.string.date_component_invalid
                    }),style=MaterialTheme.typography.labelSmall,color=WarmAmber,modifier=Modifier.padding(top=4.dp))
                }
            }
        }
        if(hint.isNotBlank())Text(hint,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.padding(top=5.dp))
    }
}
