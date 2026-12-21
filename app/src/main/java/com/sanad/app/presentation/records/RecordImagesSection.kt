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
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import com.sanad.app.R
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun RecordImagesSection(references: List<String>?) {
    if(references.isNullOrEmpty())return
    val context=LocalContext.current
    val store=remember(context) { AndroidRecordImageStore(context) }
    var opened by remember(references) { mutableStateOf<String?>(null) }
    Text(stringResource(R.string.scanned_images),style=MaterialTheme.typography.titleLarge)
    references.forEach { reference ->
        ScanImage(store,reference,480,Modifier.fillMaxWidth().height(230.dp).padding(vertical=8.dp).clickable { opened=reference })
    }
    opened?.let { reference -> Dialog(onDismissRequest={ opened=null }) {
        Surface(shape=MaterialTheme.shapes.large) { Column(Modifier.padding(12.dp)) {
            ScanImage(store,reference,1600,Modifier.fillMaxWidth().heightIn(min=240.dp,max=600.dp))
            TextButton(onClick={ opened=null }) { Text(stringResource(R.string.close_image)) }
        } }
    } }
}
private data class Preview(val image: Bitmap?)
@Composable
private fun ScanImage(store: AndroidRecordImageStore, reference: String, maxSide: Int, modifier: Modifier) {
    val result by produceState<Preview?>(null,store,reference,maxSide) {
        value=withContext(Dispatchers.IO) { Preview(runCatching { store.preview(reference,maxSide) }.getOrNull()) }
    }
    Box(modifier,contentAlignment=androidx.compose.ui.Alignment.Center) {
        val bitmap=result?.image
        if(bitmap!=null)Image(bitmap.asImageBitmap(),stringResource(R.string.scanned_images),Modifier.fillMaxSize(),contentScale=ContentScale.Fit)
        else if(result==null)CircularProgressIndicator()
        else Text(stringResource(R.string.image_unavailable))
    }
}
