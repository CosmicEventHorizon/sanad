package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Model-specific black-on-white view. All strokes derive from source pixels. */
internal object PylaiaCropPreprocessor {
    private fun percentile(sorted:FloatArray,fraction:Double):Float {
        val rank=(sorted.size-1)*fraction;val lo=floor(rank).toInt();val hi=ceil(rank).toInt()
        return (sorted[lo]+(sorted[hi]-sorted[lo])*(rank-lo)).toFloat()
    }
    fun prepare(image:Bitmap):Bitmap {
        val w=image.width;val h=image.height;val pixels=IntArray(w*h);image.getPixels(pixels,0,w,0,0,w,h)
        val gray=FloatArray(pixels.size);val opponent=FloatArray(pixels.size)
        pixels.forEachIndexed { i,p->
            gray[i]=.114f*Color.blue(p)+.587f*Color.green(p)+.299f*Color.red(p)
            opponent[i]=Color.blue(p)-(Color.red(p)+Color.green(p))*.5f
        }
        val paper=percentile(gray.copyOf().also { it.sort() },.85)
        val offsets=opponent.indices.filter { gray[it]>=paper }.map { opponent[it] }.sorted().toFloatArray()
        val offset=percentile(offsets,.5);val delta=FloatArray(pixels.size) { opponent[it]-offset }
        var count=0;var top=h;var bottom=0
        for(i in pixels.indices)if(delta[i]>18 && gray[i]<235) { count++;top=min(top,i/w);bottom=max(bottom,i/w) }
        val values=IntArray(pixels.size)
        if(count>=max(12.0,pixels.size*.015) && bottom-top>=h*.15) {
            for(i in values.indices)values[i]=(255-delta[i]*6).toInt().coerceIn(0,255)
        } else {
            val intensity=Mat(h,w,CvType.CV_8U);val background=Mat();val size=max(9,(min(h,w)*.4).roundToInt()) or 1
            val kernel=Mat.ones(size,size,CvType.CV_8U)
            try {
                val bytes=ByteArray(pixels.size) { gray[it].roundToInt().coerceIn(0,255).toByte() };intensity.put(0,0,bytes)
                Imgproc.morphologyEx(intensity,background,Imgproc.MORPH_CLOSE,kernel)
                val light=ByteArray(pixels.size);background.get(0,0,light)
                val contrast=FloatArray(pixels.size) { max(0,(light[it].toInt() and 255)-(bytes[it].toInt() and 255)).toFloat() }
                val scale=255f/max(35f,percentile(contrast.copyOf().also { it.sort() },.99))
                for(i in values.indices)values[i]=(255-contrast[i]*scale).toInt().coerceIn(0,255)
            }finally{kernel.release();background.release();intensity.release()}
        }
        for(i in values.indices) { val v=values[i];values[i]=Color.rgb(v,v,v) }
        return Bitmap.createBitmap(values,w,h,Bitmap.Config.ARGB_8888)
    }
}
