package com.sanad.app.presentation.components

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sanad.app.R
import com.sanad.app.presentation.theme.WarmAmber

@Composable
fun CollapsibleFieldCard(
    id: String, title: String, summary: String, expanded: Boolean, onToggle: ()->Unit,
    preview: String = "", attention: String? = null, content: @Composable ColumnScope.()->Unit,
) {
    val focus=LocalFocusManager.current
    val state=stringResource(if(expanded) R.string.review_expanded else R.string.review_collapsed)
    OutlinedCard(Modifier.fillMaxWidth().padding(bottom=10.dp)) {
        Row(
            Modifier.fillMaxWidth().testTag("review-group-$id")
                .semantics(mergeDescendants=true) { stateDescription=state }
                .clickable(role=Role.Button) { focus.clearFocus();onToggle() }.padding(16.dp),
            verticalAlignment=Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                Text(title,style=MaterialTheme.typography.titleMedium)
                Text(summary,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                if(attention!=null)Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(5.dp)) {
                    Icon(Icons.Rounded.WarningAmber,null,Modifier.size(16.dp),tint=WarmAmber)
                    Text(attention,style=MaterialTheme.typography.labelMedium,color=MaterialTheme.colorScheme.onSurface)
                }
                if(!expanded && preview.isNotBlank())Text(preview,style=MaterialTheme.typography.bodySmall,maxLines=1,overflow=TextOverflow.Ellipsis,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Icon(if(expanded) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,null,Modifier.padding(start=8.dp))
        }
        if(expanded)Column(Modifier.padding(start=16.dp,end=16.dp,bottom=8.dp),content=content)
    }
}

@Composable
fun FormFieldGroupPanel(
    group: FormFieldGroup, values: Map<String,String>, flags: Set<String>, labels: Map<String,String>,
    expanded: Boolean, onToggle: ()->Unit, revealKey: String? = null, collapseToken: Int = 0, field: @Composable (String)->Unit,
) {
    val keys=group.allKeys
    val filled=keys.count { !values[it].isNullOrBlank() }
    // Unanswered optional cells are not counted as low-confidence readings. They remain
    // visible/editable inside the section, including their original confidence highlighting.
    val uncertain=keys.count { it in flags && !values[it].isNullOrBlank() }
    val title=group.number?.let { stringResource(group.title,it) } ?: stringResource(group.title)
    val yes=stringResource(R.string.review_yes);val no=stringResource(R.string.review_no)
    val preview=keys.asSequence().filter { !values[it].isNullOrBlank() }.take(2).joinToString(" · ") { key ->
        val value=when(values[key]) { "true"->yes;"false"->no;else->values[key].orEmpty() }
        "${labels[key] ?: readableFieldLabel(key)}: $value"
    }
    CollapsibleFieldCard(group.id,title,stringResource(R.string.review_filled_count,filled,keys.size),expanded,onToggle,
        preview=preview,attention=if(uncertain>0)stringResource(R.string.review_attention_count,uncertain) else null) {
        if(group.children.isEmpty())group.keys.forEach { field(it) }
        else {
            var selected by rememberSaveable(group.id,collapseToken) { mutableStateOf(if(collapseToken>0)null else group.children.firstOrNull { child -> child.allKeys.any { !values[it].isNullOrBlank() } }?.id ?: group.children.firstOrNull()?.id) }
            LaunchedEffect(revealKey) {
                if(revealKey!=null)group.children.firstOrNull { revealKey in it.allKeys }?.let { selected=it.id }
            }
            group.children.forEach { child ->
                key(child.id) {
                    FormFieldGroupPanel(child,values,flags,labels,selected==child.id,{ selected=if(selected==child.id)null else child.id },revealKey,collapseToken,field)
                }
            }
        }
    }
}
