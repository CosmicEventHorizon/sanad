package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Independent interior evidence; a paper speck must not become a confident tick. */
internal object CheckboxMarkEvidence {
    /** White warp padding is unobserved image space, not an unchecked box. */
    fun hasVisiblePixels(image: Bitmap): Boolean {
        val pixels=IntArray(image.width*image.height)
        image.getPixels(pixels,0,image.width,0,0,image.width,image.height)
        return pixels.any { Color.red(it)<248 || Color.green(it)<248 || Color.blue(it)<248 }
    }
    fun refine(image: Bitmap, probability: Float): Float {
        if(min(image.width,image.height)<6)return probability
        return if(probability>=.5f) { if(hasStroke(image))probability else .49f }
            else if(hasStroke(image,coloredOnly=true)) .51f else probability
    }
    private fun hasStroke(image: Bitmap,coloredOnly: Boolean=false): Boolean {
        val w=image.width;val h=image.height;val pixels=IntArray(w*h)
        image.getPixels(pixels,0,w,0,0,w,h)
        val allocated=mutableListOf<Mat>()
        fun mat()=Mat().also(allocated::add)
        try {
            val bgr=Mat(h,w,CvType.CV_8UC3).also(allocated::add)
            bgr.put(0,0,ByteArray(w*h*3) { i->val p=pixels[i/3];when(i%3){0->Color.blue(p);1->Color.green(p);else->Color.red(p)}.toByte() })
            val smooth=mat();Imgproc.GaussianBlur(bgr,smooth,Size(3.0,3.0),.45)
            val gray=mat();Imgproc.cvtColor(smooth,gray,Imgproc.COLOR_BGR2GRAY)
            val background=mat();val kernel=Imgproc.getStructuringElement(Imgproc.MORPH_RECT,Size(5.0,5.0)).also(allocated::add)
            Imgproc.morphologyEx(gray,background,Imgproc.MORPH_CLOSE,kernel)
            val data=ByteArray(w*h*3);smooth.get(0,0,data)
            val light=ByteArray(w*h);gray.get(0,0,light)
            val bg=ByteArray(w*h);background.get(0,0,bg)
            fun percentile(values: List<Double>,fraction: Double): Double {
                val sorted=values.sorted();val position=(sorted.size-1)*fraction;val i=floor(position).toInt();val j=ceil(position).toInt()
                return sorted[i]+(sorted[j]-sorted[i])*(position-i)
            }
            val brightness=light.map { (it.toInt() and 255).toDouble() }
            val chroma=DoubleArray(w*h) { i->(data[i*3].toInt() and 255)-((data[i*3+1].toInt() and 255)+(data[i*3+2].toInt() and 255))*.5 }
            val bright=percentile(brightness,.85)
            val paper=percentile(chroma.indices.filter { brightness[it]>=bright }.map { chroma[it] },.5)
            val left=(w*.25).roundToInt();val right=(w*.75).roundToInt();val top=(h*.25).roundToInt();val bottom=(h*.75).roundToInt()
            val cw=right-left;val ch=bottom-top;val binary=ByteArray(cw*ch);var sum=0.0
            for(y in top until bottom)for(x in left until right) {
                val i=y*w+x;sum+=brightness[i]
                if((!coloredOnly && (bg[i].toInt() and 255)-brightness[i]>20) || chroma[i]-paper>22)binary[(y-top)*cw+x-left]=(-1).toByte()
            }
            if(!coloredOnly && sum/(cw*ch)<percentile(brightness,.9)*.65)return true
            val mask=Mat(ch,cw,CvType.CV_8U).also(allocated::add);mask.put(0,0,binary)
            val labels=mat();val stats=mat();val centers=mat()
            val count=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
            val area=if(coloredOnly)max(5.0,cw*ch*.04) else max(3.0,cw*ch*.018)
            return (1 until count).any { i->stats.get(i,Imgproc.CC_STAT_AREA)[0]>=area &&
                max(stats.get(i,Imgproc.CC_STAT_WIDTH)[0]/cw,stats.get(i,Imgproc.CC_STAT_HEIGHT)[0]/ch)>=.45 }
        }finally{allocated.asReversed().forEach(Mat::release)}
    }
}
