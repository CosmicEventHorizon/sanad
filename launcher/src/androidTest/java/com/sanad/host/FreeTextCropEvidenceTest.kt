package com.sanad.host

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test

/** Synthetic pixel regression: complete words, no neighbouring field or paper-edge noise. */
class FreeTextCropEvidenceTest {
    @Test fun shiftedNameLineKeepsBothWordsAndExcludesOtherFields() {
        val args=InstrumentationRegistry.getArguments()
        val candidate=args.getString("candidate");val pin=args.getString("certificate_sha256")
        assumeNotNull(candidate,pin)
        val host=InstrumentationRegistry.getInstrumentation().targetContext
        val (context,store)=CandidateOtaValidation.prepare(host,candidate!!,pin!!,isolatedData=true)
        val loaded=FeatureLoader(context,store).load(checkNotNull(store.active()))
        org.opencv.android.OpenCVLoader.initLocal()
        val boxType=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.OrientedBox")
        val constructor=boxType.constructors.single { it.parameterCount==7 }
        fun box(x:Float,y:Float,w:Float,h:Float,angle:Float=0f)=constructor.newInstance(x,y,w,h,angle,.8f,0)
        val image=Bitmap.createBitmap(1000,300,Bitmap.Config.ARGB_8888)
        Canvas(image).apply {
            drawColor(Color.WHITE)
            val ink=Paint(Paint.ANTI_ALIAS_FLAG).apply { color=Color.BLUE;textSize=42f }
            drawText("ALPHA",270f,185f,ink);drawText("BETA",450f,215f,ink)
            drawText("OTHER",750f,215f,ink);drawText("NEXT",300f,290f,ink)
            drawRect(10f,199f,25f,213f,ink)
            drawText("Name",100f,195f,Paint(ink).apply { color=Color.BLACK })
        }
        val field=box(523f,228f,556f,43f)
        val type=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.StructureGeometry")
        val companion=type.getField("Companion").get(null)
        val method=companion.javaClass.getMethod("coloredHandwriting",Bitmap::class.java,boxType,boxType,
            List::class.java,List::class.java,boxType,List::class.java,Boolean::class.javaPrimitiveType)
        try {
            val result=checkNotNull(method.invoke(companion,image,box(500f,150f,1000f,300f),field,
                listOf(field,box(820f,215f,180f,55f)),emptyList<Any>(),box(468f,198f,358f,57f,.086f),emptyList<Any>(),true))
            fun value(name:String)=boxType.getMethod(name).invoke(result) as Float
            val left=value("getCenterX")-value("getWidth")*.5f
            val right=value("getCenterX")+value("getWidth")*.5f
            val top=value("getCenterY")-value("getHeight")*.5f
            val bottom=value("getCenterY")+value("getHeight")*.5f
            assertTrue("The first word must remain",left in 245f..285f)
            assertTrue("The second word must remain",right>530f)
            assertTrue("The other field must stay outside",right<720f)
            assertTrue("Retain the upper word",top<180f)
            assertTrue("Do not include the next line",bottom<260f)
            val splitter=loaded.context.classLoader.loadClass("com.sanad.app.infrastructure.ocr.OcrTextLines")
            val lines=splitter.getMethod("split",Bitmap::class.java,Boolean::class.javaPrimitiveType)
                .invoke(splitter.getField("INSTANCE").get(null),image,true) as List<*>
            assertEquals(1,lines.size);assertSame(image,lines.single())
        } finally { image.recycle() }
    }
}
