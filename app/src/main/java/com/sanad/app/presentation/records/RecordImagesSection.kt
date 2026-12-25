package com.sanad.app.presentation.records

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.OpenInFull
import androidx.compose.foundation.background
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.shape.RoundedCornerShape
import com.sanad.app.R
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun RecordImagesSection(references: List<String>?, onOpenImage: (String)->Unit) {
    if(references.isNullOrEmpty())return
    val context=LocalContext.current
    val store=remember(context) { AndroidRecordImageStore(context) }
    references.forEachIndexed { index, reference ->
        Row(Modifier.fillMaxWidth().clickable { onOpenImage(reference) }.padding(20.dp).testTag("saved-scan-$index"),
            verticalAlignment=androidx.compose.ui.Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)) {
            ScanImage(store,reference,240,Modifier.width(48.dp).height(64.dp).clip(RoundedCornerShape(4.dp)).background(MaterialTheme.colorScheme.surfaceVariant))
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(5.dp)) {
                Text(stringResource(R.string.original_document),style=MaterialTheme.typography.bodyLarge)
                Text(stringResource(R.string.view_scan),style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.primary)
            }
            Icon(Icons.Rounded.OpenInFull,null,Modifier.size(22.dp),tint=MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
private data class Preview(val image: Bitmap?)
@Composable
internal fun ScanImage(store: AndroidRecordImageStore, reference: String, maxSide: Int, modifier: Modifier, zoomable: Boolean = false, resetToken: Int = 0) {
    val result by produceState<Preview?>(null,store,reference,maxSide) {
        value=withContext(Dispatchers.IO) { Preview(runCatching { store.preview(reference,maxSide) }.getOrNull()) }
    }
    Box(modifier,contentAlignment=androidx.compose.ui.Alignment.Center) {
        val bitmap=result?.image
        if(bitmap!=null) {
            if(zoomable)ZoomableScan(bitmap,reference,resetToken)
            else Image(bitmap.asImageBitmap(),stringResource(R.string.scanned_images),Modifier.fillMaxSize(),contentScale=ContentScale.Fit)
        }
        else if(result==null)CircularProgressIndicator()
        else Text(stringResource(R.string.image_unavailable))
    }
}
