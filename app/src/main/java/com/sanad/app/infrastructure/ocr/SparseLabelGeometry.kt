package com.sanad.app.infrastructure.ocr

import kotlin.math.*

/** A conservative layout-to-photo similarity fit when full page registration fails. */
internal object SparseLabelGeometry {
    data class Fit(val a: Double,val b: Double,val tx: Double,val ty: Double,
        val inlierIds: Set<Int>,val confidence: Float) {
        val inverse: DoubleArray get() {
            val d=a*a+b*b
            return doubleArrayOf(a/d,b/d,(-a*tx-b*ty)/d,-b/d,a/d,(b*tx-a*ty)/d,0.0,0.0,1.0)
        }
    }
    private data class Pairing(val id:Int,val reference:OrientedBox,val observed:OrientedBox)

    fun estimate(references:Map<Int,OrientedBox>,observed:Map<Int,OrientedBox>):Fit? {
        val pairs=observed.mapNotNull { (id,raw)->
            val reference=references[id] ?: return@mapNotNull null
            val box=HandwritingFieldMatcher.alignReadingAxis(raw,0f)
            if(box.confidence<.45f || listOf(box.centerX,box.centerY,box.width,box.height,box.angle).any { !it.isFinite() } ||
                minOf(reference.width,reference.height,box.width,box.height)<=1f)return@mapNotNull null
            Pairing(id,reference,box)
        }.sortedByDescending { it.observed.confidence }.take(48)
        if(pairs.isEmpty())return null
        fun support(fit:Fit):List<Pairing> {
            val scale=hypot(fit.a,fit.b)
            if(!scale.isFinite() || scale !in .05..16.0)return emptyList()
            return pairs.filter { p->
                val r=p.reference;val q=p.observed
                val dx=fit.a*r.centerX-fit.b*r.centerY+fit.tx-q.centerX
                val dy=fit.b*r.centerX+fit.a*r.centerY+fit.ty-q.centerY
                val rw=q.width/(r.width*scale);val rh=q.height/(r.height*scale)
                hypot(dx,dy)<=max(12.0,q.height*1.5) && rw in .4..2.5 && rh in .4..2.5
            }
        }
        fun residual(fit:Fit,points:List<Pairing>)=points.sumOf { p->
            hypot(fit.a*p.reference.centerX-fit.b*p.reference.centerY+fit.tx-p.observed.centerX,
                fit.b*p.reference.centerX+fit.a*p.reference.centerY+fit.ty-p.observed.centerY)/max(12f,p.observed.height)
        }/max(1,points.size)
        var best:Fit?=null;var inliers=emptyList<Pairing>();var error=Double.POSITIVE_INFINITY
        for(i in pairs.indices)for(j in i+1 until pairs.size) {
            val p=pairs[i];val q=pairs[j]
            val dx=(q.reference.centerX-p.reference.centerX).toDouble();val dy=(q.reference.centerY-p.reference.centerY).toDouble()
            val ux=(q.observed.centerX-p.observed.centerX).toDouble();val uy=(q.observed.centerY-p.observed.centerY).toDouble()
            val d=dx*dx+dy*dy
            if(d<32*32 || hypot(ux,uy)<8)continue
            val a=(ux*dx+uy*dy)/d;val b=(uy*dx-ux*dy)/d
            val candidate=Fit(a,b,p.observed.centerX-a*p.reference.centerX+b*p.reference.centerY,
                p.observed.centerY-b*p.reference.centerX-a*p.reference.centerY,emptySet(),0f)
            val selected=support(candidate);val cost=residual(candidate,selected)
            if(selected.size>inliers.size || selected.size==inliers.size && cost<error) {
                best=candidate;inliers=selected;error=cost
            }
        }
        if(best!=null && inliers.size>=2) {
            // Weighted least squares on the consensus, never just the first two labels.
            val total=inliers.sumOf { it.observed.confidence.toDouble() }
            val px=inliers.sumOf { it.reference.centerX*it.observed.confidence.toDouble() }/total
            val py=inliers.sumOf { it.reference.centerY*it.observed.confidence.toDouble() }/total
            val qx=inliers.sumOf { it.observed.centerX*it.observed.confidence.toDouble() }/total
            val qy=inliers.sumOf { it.observed.centerY*it.observed.confidence.toDouble() }/total
            var dot=0.0;var cross=0.0;var norm=0.0
            for(p in inliers) {
                val x=p.reference.centerX-px;val y=p.reference.centerY-py
                val u=p.observed.centerX-qx;val v=p.observed.centerY-qy;val w=p.observed.confidence
                dot+=w*(x*u+y*v);cross+=w*(x*v-y*u);norm+=w*(x*x+y*y)
            }
            if(norm>1) {
                val a=dot/norm;val b=cross/norm;val refined=Fit(a,b,qx-a*px+b*py,qy-b*px-a*py,emptySet(),0f)
                val selected=support(refined)
                if(selected.size>=inliers.size && residual(refined,selected)<=error+.1) { best=refined;inliers=selected }
            }
            return best.copy(inlierIds=inliers.map { it.id }.toSet(),confidence=min(.55f,.30f+.025f*inliers.size))
        }
        // One label still gives local rotation/scale. Its extrapolations require review.
        val p=pairs.first();val rw=p.observed.width/p.reference.width;val rh=p.observed.height/p.reference.height
        if(rw/rh !in .5f..2f)return null
        val scale=sqrt((rw*rh).toDouble())
        if(scale !in .05..16.0)return null
        val a=scale*cos(p.observed.angle.toDouble());val b=scale*sin(p.observed.angle.toDouble())
        return Fit(a,b,p.observed.centerX-a*p.reference.centerX+b*p.reference.centerY,
            p.observed.centerY-b*p.reference.centerX-a*p.reference.centerY,setOf(p.id),.20f)
    }

    fun transform(box:OrientedBox,matrix:DoubleArray):OrientedBox {
        fun point(x:Double,y:Double):Pair<Double,Double> {
            val d=matrix[6]*x+matrix[7]*y+matrix[8]
            return (matrix[0]*x+matrix[1]*y+matrix[2])/d to (matrix[3]*x+matrix[4]*y+matrix[5])/d
        }
        val u=box.width*.5;val v=box.height*.5;val c=cos(box.angle.toDouble());val s=sin(box.angle.toDouble())
        val corners=listOf(-u to -v,u to -v,u to v,-u to v).map { (x,y)->point(box.centerX+x*c-y*s,box.centerY+x*s+y*c) }
        val top=corners[1].first-corners[0].first to corners[1].second-corners[0].second
        return box.copy(centerX=corners.map { it.first }.average().toFloat(),centerY=corners.map { it.second }.average().toFloat(),
            width=hypot(top.first,top.second).toFloat(),height=hypot(corners[3].first-corners[0].first,corners[3].second-corners[0].second).toFloat(),
            angle=atan2(top.second,top.first).toFloat())
    }
}
