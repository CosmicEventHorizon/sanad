package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Separate only a detached, visibly slanted delimiter; ambiguous shapes abstain. */
internal object PressurePairCrop {
    fun component(image: Bitmap,key: String): Bitmap? {
        val side=when { key.endsWith("systolic_bp_mmhg")->0;key.endsWith("diastolic_bp_mmhg")->1;else->return null }
        val h=image.height;val w=image.width
        if(h<12 || w<35)return null
        val pixels=IntArray(h*w);image.getPixels(pixels,0,w,0,0,w,h)
        val maskBytes=ByteArray(h*w);var blue=0
        pixels.forEachIndexed { i,p->
            val b=Color.blue(p);val g=Color.green(p);val r=Color.red(p)
            if(b-r>12 && b-g>6 && r<245)maskBytes[i]=1
            if(b-r>30 && b-g>15 && r<230)blue++
        }
        val mask=Mat(h,w,CvType.CV_8U);val labels=Mat();val stats=Mat();val centers=Mat()
        try {
            if(blue<8) {
                val gray=Mat(h,w,CvType.CV_8U);val background=Mat()
                val bytes=ByteArray(h*w) { i->val p=pixels[i];(.299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)).roundToInt().toByte() }
                try {
                    gray.put(0,0,bytes);Imgproc.GaussianBlur(gray,background,Size(0.0,0.0),max(3.0,min(h,w)*.12))
                    val light=ByteArray(h*w);background.get(0,0,light);val margin=max(1,(h*.12).roundToInt())
                    for(i in maskBytes.indices) {
                        val g=bytes[i].toInt() and 255
                        maskBytes[i]=if(i/w>=margin && i/w<h-margin && (light[i].toInt() and 255)-g>25 && g<190)1 else 0
                    }
                }finally{background.release();gray.release()}
            }
            mask.put(0,0,maskBytes);val n=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
            val ids=IntArray(h*w);labels.get(0,0,ids)
            val visible=ids.indices.filter { ids[it]>0 }
            if(visible.size<25)return null
            val inkH=visible.maxOf { it/w }-visible.minOf { it/w }+1
            val inkW=visible.maxOf { it%w }-visible.minOf { it%w }+1
            fun stat(i:Int,c:Int)=stats.get(i,c)[0]
            val candidates=mutableListOf<Triple<Int,Double,Double>>()
            for(i in 1 until n) {
                val x=stat(i,Imgproc.CC_STAT_LEFT);val cw=stat(i,Imgproc.CC_STAT_WIDTH);val ch=stat(i,Imgproc.CC_STAT_HEIGHT);val area=stat(i,Imgproc.CC_STAT_AREA)
                if(area<5 || ch<inkH*.5 || cw>inkW*.24 || x+cw*.5 !in w*.22..w*.78)continue
                val points=visible.filter { ids[it]==i };val mx=points.map { (it%w).toDouble() }.average();val my=points.map { (it/w).toDouble() }.average()
                val xx=points.sumOf { (it%w-mx).pow(2) }/(points.size-1);val yy=points.sumOf { (it/w-my).pow(2) }/(points.size-1);val xy=points.sumOf { (it%w-mx)*(it/w-my) }/(points.size-1)
                val radius=sqrt((xx-yy).pow(2)+4*xy*xy);val large=(xx+yy+radius)*.5;val small=(xx+yy-radius)*.5
                val angle=Math.toDegrees(.5*atan2(2*xy,xx-yy))
                if(angle !in -80.0..-45.0 || small/max(large,1.0)>.03)continue
                val left=visible.filter { it%w<x-1 };val right=visible.filter { it%w>x+cw }
                if(left.size<10 || right.size<10)continue
                if(left.maxOf { it%w }-left.minOf { it%w }<inkW*.18 || right.maxOf { it%w }-right.minOf { it%w }<inkW*.12)continue
                candidates.add(Triple(i,x,cw))
            }
            if(candidates.size!=1)return null
            val (delimiter,x,cw)=candidates.single();val center=x+cw*.5
            val groups=Array(2) { mutableSetOf<Int>() }
            for(i in 1 until n) {
                if(i==delimiter || stat(i,Imgproc.CC_STAT_AREA)<max(5.0,h*w*.001))continue
                val c=stat(i,Imgproc.CC_STAT_LEFT)+stat(i,Imgproc.CC_STAT_WIDTH)*.5
                groups[if(c>center)1 else 0].add(i)
            }
            if(groups.any { it.isEmpty() })return null
            val selected=visible.filter { ids[it] in groups[side] }
            if(selected.size<10)return null
            val pad=max(3,(h*.08).roundToInt());val left=max(0,selected.minOf { it%w }-pad);val right=min(w,selected.maxOf { it%w }+1+pad)
            fun median(channel:(Int)->Int):Int {
                val values=IntArray(pixels.size) { channel(pixels[it]) };values.sort();return values[values.size/2]
            }
            val paper=Color.rgb(median(Color::red),median(Color::green),median(Color::blue))
            val output=IntArray(h*(right-left)) { i->
                val index=i/(right-left)*w+left+i%(right-left)
                if(ids[index]==delimiter)paper else pixels[index]
            }
            return Bitmap.createBitmap(output,right-left,h,Bitmap.Config.ARGB_8888)
        }finally{centers.release();stats.release();labels.release();mask.release()}
    }
}
