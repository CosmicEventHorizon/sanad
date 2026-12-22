package com.sanad.app.presentation.records

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.net.Uri
import androidx.activity.OnBackPressedDispatcher
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import com.sanad.app.R
import com.sanad.app.application.dto.RecordDraft
import com.sanad.app.application.services.*
import com.sanad.app.infrastructure.persistence.database.SanadDatabase
import com.sanad.app.infrastructure.persistence.images.AndroidRecordImageStore
import com.sanad.app.infrastructure.persistence.repository.*
import com.sanad.app.presentation.theme.SanadTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import java.io.File

class RecordImageViewerInstrumentedTest {
    @get:Rule val compose=createComposeRule()
    @Test fun savedRecordOpensPhotoAndSupportsPinchPanResetCloseAndBack() = runBlocking {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val source=File(context.cacheDir,"viewer-test.jpg")
        val bitmap=Bitmap.createBitmap(1800,2400,Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(Color.WHITE)
        val canvas=Canvas(bitmap);val paint=Paint().apply { color=Color.BLUE;strokeWidth=8f }
        for(y in 50..2350 step 100)canvas.drawLine(0f,y.toFloat(),1800f,(y+80).toFloat(),paint)
        paint.color=Color.RED;canvas.drawRect(50f,100f,600f,1500f,paint)
        source.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG,95,it) };bitmap.recycle()
        val db=Room.inMemoryDatabaseBuilder(context,SanadDatabase::class.java).build()
        val images=AndroidRecordImageStore(context)
        val service=RecordService(RecordRepository(db),PatientService(PatientRepository(db.schemaDao())),images)
        val id=service.saveVerified(RecordDraft(cin="PHOTO-VIEWER-TEST",sourceImageUri=Uri.fromFile(source).toString()))
        val refs=checkNotNull(service.get(id)?.recordImages)
        val vm=RecordsViewModel(service);val visible=mutableStateOf(true);var leftRecord=false
        lateinit var back:OnBackPressedDispatcher
        compose.setContent {
            back=checkNotNull(LocalOnBackPressedDispatcherOwner.current).onBackPressedDispatcher
            if(visible.value)SanadTheme { RecordDetailScreen(id,vm) { leftRecord=true } }
        }
        fun zoom()=compose.onNodeWithTag("scan-image-viewport").fetchSemanticsNode().config[SemanticsProperties.StateDescription]
        fun awaitImage() {
            compose.waitUntil(15000) { compose.onAllNodesWithTag("scan-image-viewport").fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithTag("scan-image-viewer").assertIsDisplayed()
        }
        try {
            compose.waitUntil(15000) { compose.onAllNodesWithTag("saved-scan-0").fetchSemanticsNodes().isNotEmpty() }
            compose.onNodeWithTag("saved-scan-0").performScrollTo().performClick();awaitImage()
            assertEquals("Zoom 100%",zoom())
            compose.onNodeWithTag("scan-image-viewport").performTouchInput {
                pinch(Offset(centerX-40,centerY),Offset(centerX-140,centerY),Offset(centerX+40,centerY),Offset(centerX+140,centerY),500)
            }
            assertNotEquals("Zoom 100%",zoom())
            val before=compose.onNodeWithTag("scan-image-viewport").captureToImage().asAndroidBitmap()
            compose.onNodeWithTag("scan-image-viewport").performTouchInput { swipe(center,center+Offset(90f,100f),400) }
            val after=compose.onNodeWithTag("scan-image-viewport").captureToImage().asAndroidBitmap()
            assertFalse("Dragging a zoomed image must pan its contents",before.sameAs(after))
            compose.onNodeWithTag("scan-image-viewport").performTouchInput {
                pinch(Offset(centerX-150,centerY),Offset(centerX-10,centerY),Offset(centerX+150,centerY),Offset(centerX+10,centerY),500)
            }
            assertEquals("Zoom 100%",zoom())
            compose.onNodeWithTag("scan-image-viewport").performTouchInput { doubleClick(center) }
            assertNotEquals("Zoom 100%",zoom())
            compose.onNodeWithTag("scan-image-reset").performClick();assertEquals("Zoom 100%",zoom())
            compose.onNodeWithTag("scan-image-close").performClick()
            compose.onNodeWithTag("scan-image-viewer").assertDoesNotExist()
            compose.onNodeWithTag("saved-scan-0").assertIsDisplayed().performClick();awaitImage()
            compose.runOnUiThread { back.onBackPressed() }
            compose.onNodeWithTag("scan-image-viewer").assertDoesNotExist();assertFalse(leftRecord)
            assertTrue(refs.all { images.resolve(it)?.isFile==true })
        } finally { compose.runOnIdle { visible.value=false };images.remove(refs);source.delete();db.close() }
    }
    @Test fun unavailableImageCanBeClosedWithoutCrashing() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        var closed=false
        compose.setContent { SanadTheme { RecordImageViewer("scans/missing-viewer-test.jpg") { closed=true } } }
        compose.waitUntil(15000) { compose.onAllNodesWithText(context.getString(R.string.image_unavailable)).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithTag("scan-image-close").performClick();assertTrue(closed)
    }
}
