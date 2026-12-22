package com.sanad.app.presentation.records

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ZoomOutMap
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.paneTitle
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.IntSize
import com.sanad.app.R
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import kotlin.math.min
import kotlin.math.roundToInt

/** Stays in the activity's existing window, including when loaded through the OTA host. */
@Composable
fun RecordImageViewer(reference: String, onClose: ()->Unit) {
    BackHandler(onBack=onClose)
    val context=LocalContext.current
    val store=remember(context) { AndroidRecordImageStore(context) }
    var reset by rememberSaveable(reference) { mutableIntStateOf(0) }
    val title=stringResource(R.string.scanned_images)
    Surface(Modifier.fillMaxSize().testTag("scan-image-viewer").semantics { paneTitle=title },color=Color.Black,contentColor=Color.White) {
        Column(Modifier.fillMaxSize()) {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                IconButton(onClick=onClose,modifier=Modifier.testTag("scan-image-close")) {
                    Icon(Icons.Rounded.Close,stringResource(R.string.close_image))
                }
                Text(title,modifier=Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
                IconButton(onClick={ reset++ },modifier=Modifier.testTag("scan-image-reset")) {
                    Icon(Icons.Rounded.ZoomOutMap,stringResource(R.string.reset_image_zoom))
                }
            }
            // Bound decoded pixels; the original file is never modified or fully decoded just to make a thumbnail.
            ScanImage(store,reference,3072,Modifier.weight(1f).fillMaxWidth(),zoomable=true,resetToken=reset)
        }
    }
}

@Composable
internal fun ZoomableScan(bitmap: Bitmap, reference: String, resetToken: Int) {
    var zoom by rememberSaveable(reference,resetToken) { mutableFloatStateOf(1f) }
    var panX by rememberSaveable(reference,resetToken) { mutableFloatStateOf(0f) }
    var panY by rememberSaveable(reference,resetToken) { mutableFloatStateOf(0f) }
    var viewport by remember { mutableStateOf(IntSize.Zero) }
    fun bounded(pan: Offset, scale: Float): Offset {
        if(viewport.width==0 || viewport.height==0)return Offset.Zero
        val fit=min(viewport.width.toFloat()/bitmap.width,viewport.height.toFloat()/bitmap.height)
        val maxX=((bitmap.width*fit*scale-viewport.width)/2).coerceAtLeast(0f)
        val maxY=((bitmap.height*fit*scale-viewport.height)/2).coerceAtLeast(0f)
        return Offset(pan.x.coerceIn(-maxX,maxX),pan.y.coerceIn(-maxY,maxY))
    }
    LaunchedEffect(viewport) { val pan=bounded(Offset(panX,panY),zoom);panX=pan.x;panY=pan.y }
    val description=stringResource(R.string.image_zoom_level,(zoom*100).roundToInt())
    Box(Modifier.fillMaxSize().clipToBounds().testTag("scan-image-viewport")
        .semantics { stateDescription=description }
        .onSizeChanged { viewport=it }
        .pointerInput(reference,resetToken,viewport) {
            detectTransformGestures { centroid, pan, factor, _ ->
                val next=(zoom*factor).coerceIn(1f,6f)
                val ratio=next/zoom
                val pivot=centroid-Offset(viewport.width/2f,viewport.height/2f)
                // Keep the document under the gesture's focal point while zooming.
                val shifted=(Offset(panX,panY)-pivot)*ratio+pivot+pan
                val limited=bounded(shifted,next)
                zoom=next;panX=limited.x;panY=limited.y
            }
        }
        .pointerInput(reference,resetToken,viewport) {
            detectTapGestures(onDoubleTap={ position ->
                val next=if(zoom>1f)1f else 2.5f
                val pivot=position-Offset(viewport.width/2f,viewport.height/2f)
                val shifted=(Offset(panX,panY)-pivot)*(next/zoom)+pivot
                val limited=bounded(shifted,next)
                zoom=next;panX=limited.x;panY=limited.y
            })
        },contentAlignment=Alignment.Center) {
        Image(bitmap.asImageBitmap(),stringResource(R.string.scanned_images),
            Modifier.fillMaxSize().graphicsLayer { scaleX=zoom;scaleY=zoom;translationX=panX;translationY=panY },contentScale=ContentScale.Fit)
    }
}
