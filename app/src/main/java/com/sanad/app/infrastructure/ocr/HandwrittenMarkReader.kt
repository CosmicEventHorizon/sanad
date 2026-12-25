package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Isolated pen strokes use shape evidence instead of a word decoder. */
internal object HandwrittenMarkReader {
    private fun strokeEndpoints(mask: Mat): Int {
        val w=mask.cols();val h=mask.rows();val bytes=ByteArray(w*h);mask.get(0,0,bytes)
        val image=IntArray(w*h) { if(bytes[it].toInt()==0)0 else 1 };val ring=IntArray(8)
        fun neighbors(i: Int) {
            ring[0]=image[i-w];ring[1]=image[i-w+1];ring[2]=image[i+1];ring[3]=image[i+w+1]
            ring[4]=image[i+w];ring[5]=image[i+w-1];ring[6]=image[i-1];ring[7]=image[i-w-1]
        }
        for(iteration in 0 until 64) {
            var changed=false
            for(phase in 0..1) {
                val remove=mutableListOf<Int>()
                for(y in 1 until h-1)for(x in 1 until w-1) {
                    val i=y*w+x;if(image[i]==0)continue
                    neighbors(i);val count=ring.sum();var transitions=0
                    for(k in 0..7)if(ring[k]==0 && ring[(k+1)%8]==1)transitions++
                    val first=ring[0]*ring[2]*(if(phase==0)ring[4] else ring[6])
                    val second=(if(phase==0)ring[2] else ring[0])*ring[4]*ring[6]
                    if(count in 2..6 && transitions==1 && first==0 && second==0)remove.add(i)
                }
                if(remove.isNotEmpty()) { changed=true;remove.forEach { image[it]=0 } }
            }
            if(!changed)break
        }
        val endpoints=ByteArray(w*h)
        for(y in 1 until h-1)for(x in 1 until w-1) {
            val i=y*w+x;if(image[i]==0)continue
            neighbors(i);if(ring.sum()==1)endpoints[i]=(-1).toByte()
        }
        val points=Mat(h,w,CvType.CV_8U);val expanded=Mat();val labels=Mat();val kernel=Mat.ones(9,9,CvType.CV_8U)
        try {
            points.put(0,0,endpoints);Imgproc.dilate(points,expanded,kernel)
            return Imgproc.connectedComponents(expanded,labels)-1
        }finally{kernel.release();labels.release();expanded.release();points.release()}
    }
    private data class P(val x: Double,val y: Double) {
        operator fun minus(b: P)=P(x-b.x,y-b.y)
        operator fun plus(b: P)=P(x+b.x,y+b.y)
        operator fun times(s: Double)=P(x*s,y*s)
        fun cross(b: P)=x*b.y-y*b.x
        fun length()=hypot(x,y)
    }
    fun recognize(image: Bitmap): PpOcrResult? {
        recognizeAtScale(image,64)?.let { return it }
        // Recover rasterization-sensitive tips only with two agreeing grids.
        val smaller=recognizeAtScale(image,56) ?: return null
        val larger=recognizeAtScale(image,72) ?: return null
        if(smaller.text!=larger.text)return null
        return PpOcrResult(smaller.text,minOf(.9f,smaller.confidence,larger.confidence))
    }
    private fun recognizeAtScale(image: Bitmap,targetSize: Int): PpOcrResult? {
        val h=image.height;val w=image.width
        if(min(h,w)<4)return null
        val pixels=IntArray(h*w);image.getPixels(pixels,0,w,0,0,w,h)
        val binary=ByteArray(h*w);val seeds=BooleanArray(h*w);var blue=0
        pixels.forEachIndexed { i,p->
            if(Color.blue(p)-Color.red(p)>12 && Color.blue(p)-Color.green(p)>6 && Color.red(p)<245)binary[i]=(-1).toByte()
            if(Color.blue(p)-Color.red(p)>30 && Color.blue(p)-Color.green(p)>15 && Color.red(p)<230) { seeds[i]=true;blue++ }
        }
        val allocated=mutableListOf<Mat>()
        fun mat()=Mat().also(allocated::add)
        try {
            if(blue<3) {
                val gray=Mat(h,w,CvType.CV_8U).also(allocated::add)
                val bytes=ByteArray(h*w) { i->val p=pixels[i];(.299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)).roundToInt().toByte() }
                gray.put(0,0,bytes);val background=mat()
                Imgproc.GaussianBlur(gray,background,Size(0.0,0.0),max(3.0,min(h,w)*.12))
                val light=ByteArray(h*w);background.get(0,0,light)
                val margin=max(1,(h*.14).roundToInt())
                for(i in binary.indices) {
                    val y=i/w;val g=bytes[i].toInt() and 255;val bg=light[i].toInt() and 255
                    binary[i]=if(y>=margin && y<h-margin && bg-g>25 && g<190)(-1).toByte() else 0
                }
            }
            val mask=Mat(h,w,CvType.CV_8U).also(allocated::add);mask.put(0,0,binary)
            val labels=mat();val stats=mat();val centers=mat()
            val count=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
            val ids=IntArray(h*w);labels.get(0,0,ids)
            val seedCounts=IntArray(count);ids.forEachIndexed { i,id->if(seeds[i])seedCounts[id]++ }
            val good=BooleanArray(count);var components=0
            for(i in 1 until count)if(stats.get(i,Imgproc.CC_STAT_AREA)[0]>=max(3.0,h*w*.0003) && (blue<3 || seedCounts[i]>=2)) { good[i]=true;components++ }
            if(components>4)return null
            var left=w;var right=0;var top=h;var bottom=0;val points=mutableListOf<P>()
            ids.forEachIndexed { i,id->if(id in good.indices && good[id]) {
                val x=i%w;val y=i/w;left=min(left,x);right=max(right,x);top=min(top,y);bottom=max(bottom,y);points.add(P(x.toDouble(),y.toDouble()))
            } }
            if(points.size<10)return null
            // A coloured fragment of one letter must not turn a whole word
            // into a symbol. Account for the remaining visible foreground.
            val gray=IntArray(h*w) { i->val p=pixels[i];(.299*Color.red(p)+.587*Color.green(p)+.114*Color.blue(p)).roundToInt().coerceIn(0,255) }
            val sorted=gray.sorted();val rank=(sorted.size-1)*.85
            val paper=sorted[floor(rank).toInt()]*(1-(rank-floor(rank)))+sorted[ceil(rank).toInt()]*(rank-floor(rank))
            val foreground=Mat(h,w,CvType.CV_8U).also(allocated::add)
            foreground.put(0,0,ByteArray(h*w) { if(gray[it]<min(220.0,paper-18))1 else 0 })
            val rules=mat();val ruleKernel=Mat.ones(1,max(12,(w*.6).roundToInt()),CvType.CV_8U).also(allocated::add)
            Imgproc.morphologyEx(foreground,rules,Imgproc.MORPH_OPEN,ruleKernel)
            val ruleBytes=ByteArray(h*w);rules.get(0,0,ruleBytes)
            for(y in (h*.15).roundToInt() until (h*.85).roundToInt())for(x in 0 until w)ruleBytes[y*w+x]=0
            rules.put(0,0,ruleBytes)
            val expandedRules=mat();val verticalKernel=Mat.ones(3,1,CvType.CV_8U).also(allocated::add)
            Imgproc.dilate(rules,expandedRules,verticalKernel)
            org.opencv.core.Core.subtract(foreground,expandedRules,foreground)
            val proposed=Mat(h,w,CvType.CV_8U).also(allocated::add)
            proposed.put(0,0,ByteArray(h*w) { if(ids[it] in good.indices && good[ids[it]])1 else 0 })
            val explained=mat();val halo=Mat.ones(3,3,CvType.CV_8U).also(allocated::add)
            Imgproc.dilate(proposed,explained,halo)
            val dark=ByteArray(h*w);val covered=ByteArray(h*w)
            foreground.get(0,0,dark);explained.get(0,0,covered)
            var visible=0;var outside=0
            dark.forEachIndexed { i,v->if(v.toInt()!=0) { visible++;if(covered[i].toInt()==0)outside++ } }
            if(outside>max(8.0,visible*.2))return null
            val bw=right-left+1;val bh=bottom-top+1
            if(bw.toDouble()/bh>1.6) {
                val mx=points.map(P::x).average();val my=points.map(P::y).average()
                val xx=points.sumOf { (it.x-mx).pow(2) };val yy=points.sumOf { (it.y-my).pow(2) };val xy=points.sumOf { (it.x-mx)*(it.y-my) }
                val radius=sqrt((xx-yy).pow(2)+4*xy*xy);val large=(xx+yy+radius)*.5;val small=(xx+yy-radius)*.5
                val angle=.5*atan2(2*xy,xx-yy)
                val corridor=points.count { abs(-(it.x-mx)*sin(angle)+(it.y-my)*cos(angle))<=max(2.5,bw*.03) }.toDouble()/points.size
                if(small/max(large,1.0)<.035 && abs(sin(angle))<.5 && corridor>=.95)return PpOcrResult("-",.96f)
            }
            if(bw.toDouble()/bh !in .35..2.4)return null
            val scale=targetSize.toDouble()/max(bw+6,bh+6)
            val small=mat()
            // Preserve the actual scale in nearest-neighbor sampling. Passing
            // rounded dimensions instead changes the sampling grid, which can
            // merge skeleton tips and differs from source qualification.
            val tight=Mat.zeros(bh+6,bw+6,CvType.CV_8U).also(allocated::add)
            points.forEach { tight.put((it.y-top+3).toInt(),(it.x-left+3).toInt(),255.0) }
            Imgproc.resize(tight,small,Size(0.0,0.0),scale,scale,Imgproc.INTER_NEAREST)
            val tw=small.cols();val th=small.rows()
            val contours=mutableListOf<org.opencv.core.MatOfPoint>();val hierarchy=mat();val contourInput=small.clone().also(allocated::add)
            try {
                Imgproc.findContours(contourInput,contours,hierarchy,Imgproc.RETR_TREE,Imgproc.CHAIN_APPROX_SIMPLE)
                if(contours.indices.any { hierarchy.get(0,it)[3]>=0 && Imgproc.contourArea(contours[it])>max(3.0,tw*th*.003) })return null
            }finally{contours.forEach(Mat::release)}
            val endpoints=strokeEndpoints(small)
            val normalized=mutableListOf<P>();val data=ByteArray(tw*th);small.get(0,0,data)
            data.forEachIndexed { i,v->if(v.toInt()!=0)normalized.add(P((i%tw).toDouble(),(i/tw).toDouble())) }
            val lineMat=mat();Imgproc.HoughLinesP(small,lineMat,1.0,Math.PI/180,8,max(tw,th)*.22,5.0)
            val lines=(0 until min(24,lineMat.rows())).map { i->lineMat.get(i,0).let { P(it[0],it[1]) to P(it[2],it[3]) } }
            var best: PpOcrResult?=null
            for(i in lines.indices)for(j in i+1 until lines.size) {
                val a=lines[i].first;val b=lines[j].first;val u=lines[i].second-a;val v=lines[j].second-b
                val lu=u.length();val lv=v.length();val cross=u.cross(v)
                if(lu<1 || lv<1 || abs(cross)/(lu*lv)<.65)continue
                val intersection=a+u*((b-a).cross(v)/cross)
                if(intersection.x !in tw*.15..tw*.85 || intersection.y !in th*.15..th*.92)continue
                val coverage=normalized.count { p->min(abs(u.cross(p-a))/lu,abs(v.cross(p-b))/lv)<max(2.0,min(tw,th)*.09) }.toDouble()/normalized.size
                // Bowed cross arms still need four endpoints and all quadrants.
                if(coverage<.83)continue
                val axisA=abs(sin(2*atan2(u.y,u.x)));val axisB=abs(sin(2*atan2(v.y,v.x)))
                var symbol: String?=null
                if(axisA+axisB<1.2) {
                    // A curved f/t hook must not become a plus.
                    if(endpoints==4 && coverage>=.94 && intersection.y in th*.25..th*.75)symbol="+"
                }
                else {
                    val quadrants=listOf(1 to 1,1 to -1,-1 to 1,-1 to -1).map { (sx,sy)->normalized.count { (it.x-intersection.x)*sx>1 && (it.y-intersection.y)*sy>1 }.toDouble()/normalized.size }
                    if(endpoints==4 && quadrants.min()>.04 && intersection.x in tw*.25..tw*.75 && intersection.y in th*.25..th*.75)symbol="X"
                    else if(coverage>=.85 && endpoints==2 && intersection.y>th*.58 && normalized.count { it.y-intersection.y>3 }.toDouble()/normalized.size<.12 &&
                        normalized.count { it.x-intersection.x < -2 && it.y-intersection.y < -2 }.toDouble()/normalized.size>.12 &&
                        normalized.count { it.x-intersection.x > 2 && it.y-intersection.y < -2 }.toDouble()/normalized.size>.12) {
                        val leftHeight=normalized.filter { it.x-intersection.x < -2 }.maxOf { intersection.y-it.y }
                        val rightHeight=normalized.filter { it.x-intersection.x > 2 }.maxOf { intersection.y-it.y }
                        if(leftHeight<rightHeight*.75)symbol="V"
                    }
                }
                val confidence=min(.98,.90+(coverage-.87)*.5).toFloat()
                if(symbol!=null && (best==null || confidence>best!!.confidence))best=PpOcrResult(symbol,confidence)
            }
            return best
        } finally { allocated.asReversed().forEach(Mat::release) }
    }
}
