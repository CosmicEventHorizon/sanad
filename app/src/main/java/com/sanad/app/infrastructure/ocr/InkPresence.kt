package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Stroke evidence prevents paper texture and dotted rules reaching word OCR. */
internal object InkPresence {
    /** A table's outline or photographed halftone fill can look like writing.
     * Require strokes after removing that texture. */
    fun hasInteriorStroke(image:Bitmap):Boolean {
        val w=image.width;val h=image.height
        if(min(w,h)<7)return hasInk(image)
        val pixels=IntArray(w*h);image.getPixels(pixels,0,w,0,0,w,h)
        if(pixels.count { Color.blue(it)-Color.red(it)>30 && Color.blue(it)-Color.green(it)>15 && Color.red(it)<230 }>=max(3.0,w*h*.0002))return true
        val gray=Mat(h,w,CvType.CV_8U);val smooth=Mat();val background=Mat();val mask=Mat(h,w,CvType.CV_8U)
        val labels=Mat();val stats=Mat();val centers=Mat();val kernel=Mat.ones(15,15,CvType.CV_8U)
        try {
            gray.put(0,0,ByteArray(pixels.size) { i->
                (.299*Color.red(pixels[i])+.587*Color.green(pixels[i])+.114*Color.blue(pixels[i])).roundToInt().toByte()
            })
            Imgproc.GaussianBlur(gray,smooth,org.opencv.core.Size(7.0,7.0),0.0)
            Imgproc.morphologyEx(smooth,background,Imgproc.MORPH_CLOSE,kernel)
            val a=ByteArray(pixels.size);val b=ByteArray(pixels.size);smooth.get(0,0,a);background.get(0,0,b)
            val mx=max(1,(w*.15f).toInt());val my=max(1,(h*.15f).toInt())
            mask.put(0,0,ByteArray(pixels.size) { i->
                if(i%w in mx until w-mx && i/w in my until h-my && (b[i].toInt() and 255)-(a[i].toInt() and 255)>35)1 else 0
            })
            val count=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
            return (1 until count).any { i->stats.get(i,Imgproc.CC_STAT_AREA)[0]>=max(12.0,w*h*.002) &&
                stats.get(i,Imgproc.CC_STAT_HEIGHT)[0]>=4 && stats.get(i,Imgproc.CC_STAT_WIDTH)[0]>=2 }
        } finally { kernel.release();centers.release();stats.release();labels.release();mask.release();background.release();smooth.release();gray.release() }
    }

    fun hasInk(image: Bitmap): Boolean {
        val h=image.height;val w=image.width
        if(min(h,w)<3)return false
        val pixels=IntArray(h*w);image.getPixels(pixels,0,w,0,0,w,h)
        var blue=0
        val gray=IntArray(h*w);val histogram=IntArray(256)
        pixels.forEachIndexed { i,p->
            if(Color.blue(p)-Color.red(p)>30 && Color.blue(p)-Color.green(p)>15 && Color.red(p)<230)blue++
            gray[i]=(.299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)).roundToInt().coerceIn(0,255)
            histogram[gray[i]]++
        }
        if(blue>=max(3.0,h*w*.0002))return true
        var total=0;var paper=255
        for(i in histogram.indices) {
            total+=histogram[i]
            if(total>=pixels.size*.85) { paper=i;break }
        }
        val threshold=min(190,paper-20)
        val bytes=ByteArray(h*w) { if(gray[it]<threshold)1 else 0 }
        // Flat gray printed blocks need local stroke contrast. Absolute darkness
        // alone mistakes their paper texture for handwriting. Coloured paper and
        // high-contrast text retain the ordinary evidence path.
        val inner=ArrayList<Int>()
        for(y in (h*.12).roundToInt() until max((h*.12).roundToInt()+1,(h*.88).roundToInt()))
            for(x in (w*.08).roundToInt() until max((w*.08).roundToInt()+1,(w*.92).roundToInt()))inner.add(gray[y*w+x])
        inner.sort()
        fun quantile(f:Double):Double {
            val p=(inner.size-1)*f;val lo=p.toInt();val hi=ceil(p).toInt()
            return inner[lo]+(inner[hi]-inner[lo])*(p-lo)
        }
        val chroma=IntArray(pixels.size) { i->
            val p=pixels[i];max(Color.red(p),max(Color.green(p),Color.blue(p)))-min(Color.red(p),min(Color.green(p),Color.blue(p)))
        }.also { it.sort() }
        val shaded=quantile(.9)<180 && quantile(.75)-quantile(.25)<20 && chroma[chroma.size/2]<18
        if(shaded) {
            val intensity=Mat(h,w,CvType.CV_8U);val background=Mat()
            val size=max(7,min(15,(min(h,w)*.2).roundToInt())) or 1
            val kernel=Mat.ones(size,size,CvType.CV_8U)
            try {
                intensity.put(0,0,ByteArray(gray.size) { gray[it].toByte() })
                Imgproc.morphologyEx(intensity,background,Imgproc.MORPH_CLOSE,kernel)
                val values=ByteArray(gray.size);background.get(0,0,values)
                for(i in bytes.indices)if((values[i].toInt() and 255)-gray[i]<=35)bytes[i]=0
            } finally { kernel.release();background.release();intensity.release() }
        }
        val mask=Mat(h,w,CvType.CV_8U);val labels=Mat();val stats=Mat();val centers=Mat();val lines=Mat()
        try {
            mask.put(0,0,bytes)
            Imgproc.HoughLinesP(mask,lines,1.0,Math.PI/180,max(8,(w*.1).roundToInt()),max(24.0,w*.6),max(4.0,w*.1))
            for(i in 0 until lines.rows()) {
                val line=lines.get(i,0);val x1=line[0];val y1=line[1];val x2=line[2];val y2=line[3]
                if(abs(y2-y1)>abs(x2-x1)*.22)continue
                if(min(y1,y2)>h*.65 || max(y1,y2)<h*.35)
                    Imgproc.line(mask,org.opencv.core.Point(x1,y1),org.opencv.core.Point(x2,y2),org.opencv.core.Scalar(0.0),max(5,(h*.18).roundToInt()))
            }
            val count=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
            for(i in 1 until count) {
                val y=stats.get(i,Imgproc.CC_STAT_TOP)[0];val cw=stats.get(i,Imgproc.CC_STAT_WIDTH)[0]
                val ch=stats.get(i,Imgproc.CC_STAT_HEIGHT)[0];val area=stats.get(i,Imgproc.CC_STAT_AREA)[0]
                if(area<max(6.0,h*w*.0002))continue
                if(ch>=max(4.0,min(8.0,h*.16)))return true
                if(cw>=8 && cw<w*.7 && y+ch*.5>h*.3 && y+ch*.5<h*.7)return true
            }
            return false
        } finally { lines.release();centers.release();stats.release();labels.release();mask.release() }
    }
}
