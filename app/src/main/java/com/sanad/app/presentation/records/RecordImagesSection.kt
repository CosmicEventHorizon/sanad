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
import com.sanad.app.R
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun RecordImagesSection(references: List<String>?, onOpenImage: (String)->Unit) {
    if(references.isNullOrEmpty())return
    val context=LocalContext.current
    val store=remember(context) { AndroidRecordImageStore(context) }
    Text(stringResource(R.string.scanned_images),style=MaterialTheme.typography.titleLarge)
    references.forEachIndexed { index, reference ->
        ScanImage(store,reference,480,Modifier.fillMaxWidth().height(230.dp).padding(vertical=8.dp)
            .testTag("saved-scan-$index").clickable { onOpenImage(reference) })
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
