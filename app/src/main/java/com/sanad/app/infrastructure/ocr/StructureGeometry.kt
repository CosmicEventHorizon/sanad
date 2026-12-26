package com.sanad.app.infrastructure.ocr

import android.graphics.Bitmap
import android.graphics.Color
import org.json.JSONObject
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.imgproc.Imgproc
import kotlin.math.*

/** Observed outlines refine field locations; expected answers never enter geometry. */
internal class StructureGeometry(
    layout: JSONObject,
    observations: List<OrientedBox>,
    references: Map<Int,OrientedBox>,
    observedLabels: Map<Int,OrientedBox>,
    private val offsetX: Float,
    private val offsetY: Float,
    private val registrationConfidence: Float = 1f,
) {
    data class Located(val box: OrientedBox,val witness: Float,val method: String)
    private data class Edge(val cost: Float,val expected: Int,val actual: Int)
    private val evidence=observedLabels.mapNotNull { (id,raw)->
        val expected=references[id] ?: return@mapNotNull null
        val b=HandwritingFieldMatcher.alignReadingAxis(raw,0f)
        if(b.confidence<.3f || b.width/expected.width !in .3f..3f || b.height/expected.height !in .3f..3f)null
        else TableGridGeometry.Evidence(expected,b,b.confidence)
    }
    private val outlines: List<OrientedBox>
    private val matched=mutableMapOf<Int,OrientedBox>()
    private val grid:TableGridGeometry
    // Keep established free-text geometry outside tables unchanged: table
    // reconstruction must not move unrelated fields.
    private val nonTableEvidence=observedLabels.mapNotNull { (id,raw)->
        val expected=references[id] ?: return@mapNotNull null
        val b=HandwritingFieldMatcher.alignReadingAxis(raw,0f)
        if(b.confidence<.5f || hypot(b.centerX-expected.centerX,b.centerY-expected.centerY)>=120f ||
            b.width/expected.width !in .4f..2.5f || b.height/expected.height !in .4f..2.5f)null
        else TableGridGeometry.Evidence(expected,b)
    }
    val hasEvidence get()=grid.tableCount>0 && (evidence.isNotEmpty() || grid.observedCount>0)
    fun diagnostic()=JSONObject().put("tables",grid.tableCount).put("indexed_observed_cells",grid.observedCount).put("indexed_inferred_cells",grid.inferredCount)
    fun anchor(canonical:FloatArray):OrientedBox = grid.transform(OrientedBox(
        (canonical[0]+canonical[2])*827f+offsetX,(canonical[1]+canonical[3])*1169.5f+offsetY,
        (canonical[2]-canonical[0])*1654f,(canonical[3]-canonical[1])*2339f,0f,.4f))

    init {
        val nodes=layout.getJSONArray("outlines")
        outlines=(0 until nodes.length()).map { i->
            val node=nodes.getJSONObject(i);val points=node.getJSONArray("points")
            val raw=(0 until 4).map { j->points.getJSONArray(j).let { it.getDouble(0).toFloat()+offsetX to it.getDouble(1).toFloat()+offsetY } }
            val cx=raw.map { it.first }.average().toFloat();val cy=raw.map { it.second }.average().toFloat()
            val ordered=raw.sortedBy { atan2(it.second-cy,it.first-cx) };val first=ordered.indices.minBy { ordered[it].first+ordered[it].second }
            val q=(0 until 4).map { ordered[(first+it)%4] }
            OrientedBox(cx,cy,hypot(q[1].first-q[0].first,q[1].second-q[0].second),
                hypot(q[3].first-q[0].first,q[3].second-q[0].second),atan2(q[1].second-q[0].second,q[1].first-q[0].first),1f,node.getInt("class_id"))
        }
        grid=TableGridGeometry(outlines.indices.filter { outlines[it].classId==1 }.associateWith { outlines[it] },observations,evidence)
        val actual=observations.map { HandwritingFieldMatcher.alignReadingAxis(it,0f) }
        val edges=mutableListOf<Edge>()
        outlines.forEachIndexed { i,node->
            if(node.classId!=0)return@forEachIndexed
            val predicted=if(grid.tableCount>0)grid.transform(node) else nonTableTransform(node,node.centerX,node.centerY)
            actual.forEachIndexed inner@ { j,b->
                if(b.classId!=node.classId)return@inner
                val distance=hypot(b.centerX-predicted.centerX,b.centerY-predicted.centerY)
                if(distance>max(40f,min(75f,min(node.width,node.height)*1.1f)))return@inner
                val rw=b.width/predicted.width;val rh=b.height/predicted.height
                if(min(rw,rh)<.45f || max(rw,rh)>2.1f)return@inner
                edges.add(Edge(distance/max(18f,min(node.width,node.height))+.6f*(abs(ln(rw))+abs(ln(rh)))+.1f*(1-b.confidence),i,j))
            }
        }
        val used=mutableSetOf<Int>()
        edges.sortedBy(Edge::cost).forEach { edge->
            if(edge.expected !in matched && edge.actual !in used) {
                matched[edge.expected]=actual[edge.actual];used.add(edge.actual)
            }
        }
    }

    private fun nonTableTransform(box:OrientedBox,x:Float,y:Float):OrientedBox {
        val neighbors=nonTableEvidence.sortedBy { hypot(it.reference.centerX-x,it.reference.centerY-y) }.take(6)
        if(neighbors.isEmpty())return box
        fun median(values:List<Float>):Float {
            val s=values.sorted();return (s[(s.size-1)/2]+s[s.size/2])*.5f
        }
        fun dx(p:TableGridGeometry.Evidence)=p.observed.centerX-p.reference.centerX
        fun dy(p:TableGridGeometry.Evidence)=p.observed.centerY-p.reference.centerY
        val mx=median(neighbors.map(::dx));val my=median(neighbors.map(::dy))
        val closest=neighbors.first();val radius=max(40f,hypot(dx(closest)-mx,dy(closest)-my)*1.05f+1f)
        val valid=neighbors.filter { hypot(dx(it)-mx,dy(it)-my)<radius }
        if(valid.isEmpty())return box.copy(centerX=box.centerX+mx,centerY=box.centerY+my)
        var total=0f;var sx=0f;var sy=0f
        for(p in valid) {
            val distance=max(30f,hypot(p.reference.centerX-x,p.reference.centerY-y));val weight=1f/(distance*distance)
            total+=weight;sx+=weight*dx(p);sy+=weight*dy(p)
        }
        return box.copy(centerX=box.centerX+sx/total,centerY=box.centerY+sy/total)
    }

    fun region(canonical: FloatArray,relative: FloatArray,checkbox: Boolean=false,expandForInk: Boolean=false): Located {
        val w=(canonical[2]-canonical[0])*1654f;val h=(canonical[3]-canonical[1])*2339f
        val cx=(canonical[0]+canonical[2])*827f+offsetX+((relative[0]+relative[2])*.5f-.5f)*w
        val cy=(canonical[1]+canonical[3])*1169.5f+offsetY+((relative[1]+relative[3])*.5f-.5f)*h
        val width=(relative[2]-relative[0])*w;val height=(relative[3]-relative[1])*h
        if(checkbox) {
            val index=outlines.indices.filter { outlines[it].classId==0 }.minByOrNull { hypot(outlines[it].centerX-cx,outlines[it].centerY-cy) }
            if(index!=null && hypot(outlines[index].centerX-cx,outlines[index].centerY-cy)<max(10f,width*.8f)) {
                matched[index]?.let { b->return Located(b.copy(width=b.width*1.16f,height=b.height*1.16f,confidence=min(b.confidence,registrationConfidence)),min(b.confidence,registrationConfidence),"observed_checkbox") }
            }
        } else {
            val index=outlines.indices.filter { i->
                val b=outlines[i];val dx=cx-b.centerX;val dy=cy-b.centerY
                b.classId==1 && i in grid.cells && abs(dx*cos(b.angle)+dy*sin(b.angle))<=b.width*.5f &&
                    abs(-dx*sin(b.angle)+dy*cos(b.angle))<=b.height*.5f && b.width*b.height>=width*height*.35f
            }.minByOrNull { outlines[it].width*outlines[it].height }
            if(index!=null) {
                val cell=grid.cells.getValue(index);val b=cell.box
                return Located(b.copy(width=b.width*.98f,height=b.height*.98f,confidence=min(b.confidence,registrationConfidence)),
                    min(b.confidence,registrationConfidence),if(cell.observed)"indexed_observed_cell" else "indexed_inferred_cell")
            }
        }
        val original=OrientedBox(cx,cy,width,height,0f,.5f)
        val predicted=if(checkbox && grid.tableCount>0)grid.transform(original) else nonTableTransform(original,
            (canonical[0]+canonical[2])*827f+offsetX,(canonical[1]+canonical[3])*1169.5f+offsetY)
        val mx=if(checkbox || !expandForInk)0f else max(70f,min(200f,max(width*.5f,height*3f)))
        val my=if(checkbox || !expandForInk)0f else max(24f,min(64f,height*1.2f))
        val confidence=min(.5f,registrationConfidence)
        return Located(predicted.copy(width=predicted.width+2*mx,height=predicted.height+2*my,confidence=confidence),confidence,"fused_geometry_interpolation")
    }

    companion object {
        fun isCheckboxMark(box: OrientedBox,checkboxes: List<OrientedBox>): Boolean {
            val a=box.axisAlignedBounds();val area=max(1f,(a[2]-a[0])*(a[3]-a[1]))
            return checkboxes.any { square->
                if(box.width*box.height>square.width*square.height*1.8f)false else {
                    val b=square.axisAlignedBounds()
                    max(0f,min(a[2],b[2])-max(a[0],b[0]))*max(0f,min(a[3],b[3])-max(a[1],b[1]))/area>.65f
                }
            }
        }
        /** Estimate actual coloured-ink bounds. No recognition or inpainting. */
        fun coloredHandwriting(crop: Bitmap,region: OrientedBox,ownStrict: OrientedBox?=null,otherRegions: List<OrientedBox> = emptyList(),excludedRegions: List<OrientedBox> = emptyList(),neuralSupport: OrientedBox?=null,printedLabels: List<OrientedBox> = emptyList(),completeLine:Boolean=false): OrientedBox? {
            val w=crop.width;val h=crop.height
            if(w<4 || h<4)return null
            val pixels=IntArray(w*h);crop.getPixels(pixels,0,w,0,0,w,h)
            val binary=ByteArray(w*h)
            val seeds=BooleanArray(w*h);val support=BooleanArray(w*h)
            val bounds=region.axisAlignedBounds()
            val neighbors=otherRegions.filter { b->val q=b.axisAlignedBounds();q[0]<=bounds[2] && q[2]>=bounds[0] && q[1]<=bounds[3] && q[3]>=bounds[1] }
            val labelsNearby=printedLabels.filter { b->val q=b.axisAlignedBounds();q[0]<=bounds[2] && q[2]>=bounds[0] && q[1]<=bounds[3] && q[3]>=bounds[1] }
            fun inside(box: OrientedBox,x: Float,y: Float): Boolean {
                val dx=x-box.centerX;val dy=y-box.centerY
                return abs(dx*cos(box.angle)+dy*sin(box.angle))<=box.width*.5f && abs(-dx*sin(box.angle)+dy*cos(box.angle))<=box.height*.5f
            }
            fun distance(box: OrientedBox,x: Float,y: Float): Float {
                val dx=x-box.centerX;val dy=y-box.centerY
                return hypot(max(0f,abs(dx*cos(box.angle)+dy*sin(box.angle))-box.width*.5f),max(0f,abs(-dx*sin(box.angle)+dy*cos(box.angle))-box.height*.5f))
            }
            pixels.forEachIndexed { i,p->
                if(Color.blue(p)-Color.red(p)>12 && Color.blue(p)-Color.green(p)>6 && Color.red(p)<245) {
                    val dx=((i%w).toFloat()/(w-1)-.5f)*region.width;val dy=((i/w).toFloat()/(h-1)-.5f)*region.height
                    val x=region.centerX+dx*cos(region.angle)-dy*sin(region.angle);val y=region.centerY+dx*sin(region.angle)+dy*cos(region.angle)
                    val strong=Color.blue(p)-Color.red(p)>30 && Color.blue(p)-Color.green(p)>15 && Color.red(p)<230
                    if(excludedRegions.none { inside(it,x,y) } && (strong || labelsNearby.none { inside(it,x,y) })) {
                        binary[i]=1
                        seeds[i]=strong
                        support[i]=neuralSupport!=null && neuralSupport.confidence>=.75f && inside(neuralSupport,x,y)
                    }
                }
            }
            val mask=Mat(h,w,CvType.CV_8U);val labels=Mat();val stats=Mat();val centers=Mat()
            try {
                mask.put(0,0,binary)
                val count=Imgproc.connectedComponentsWithStats(mask,labels,stats,centers)
                val ids=IntArray(w*h);labels.get(0,0,ids)
                val seedCounts=IntArray(count);val supportCounts=IntArray(count)
                ids.forEachIndexed { i,id->if(seeds[i])seedCounts[id]++;if(support[i])supportCounts[id]++ }
                val good=BooleanArray(count)
                val strokeIds=mutableListOf<Int>();val strokes=mutableListOf<OrientedBox>()
                for(i in 1 until count) {
                    val cw=stats.get(i,Imgproc.CC_STAT_WIDTH)[0];val ch=stats.get(i,Imgproc.CC_STAT_HEIGHT)[0]
                    val area=stats.get(i,Imgproc.CC_STAT_AREA)[0]
                    val centerX=centers.get(i,0)[0];val centerY=centers.get(i,1)[0]
                    val dx=(centerX.toFloat()/(w-1)-.5f)*region.width;val dy=(centerY.toFloat()/(h-1)-.5f)*region.height
                    val x=region.centerX+dx*cos(region.angle)-dy*sin(region.angle);val y=region.centerY+dx*sin(region.angle)+dy*cos(region.angle)
                    // Assign whole connected strokes, never a sliced-off tail
                    // from the writing on the line above or below this field.
                    val lineWitness=neuralSupport==null || neuralSupport.confidence<.75f || ownStrict==null || ownStrict.height>neuralSupport.height*2 ||
                        abs(-(x-neuralSupport.centerX)*sin(neuralSupport.angle)+(y-neuralSupport.centerY)*cos(neuralSupport.angle))<=max(8f,neuralSupport.height*.75f)
                    val owned=lineWitness && (ownStrict==null || (abs(-(x-ownStrict.centerX)*sin(ownStrict.angle)+(y-ownStrict.centerY)*cos(ownStrict.angle))<=max(8f,ownStrict.height*.85f) &&
                        neighbors.none { distance(it,x,y)+1f<distance(ownStrict,x,y) }))
                    val eligible=(seedCounts[i]>=2 || supportCounts[i]>=area*.65) && area>=max(3.0,h*w*.00003) && (ch>=max(3.0,min(8.0,h*.07)) || cw>=8 && area>=8) && cw<w*.98 && ch<h*.98
                    good[i]=owned && eligible
                    if(completeLine && eligible) {
                        strokeIds+=i;strokes+=OrientedBox(x,y,cw.toFloat()/(w-1)*region.width,
                            ch.toFloat()/(h-1)*region.height,region.angle,.65f)
                    }
                }
                val legacy=if(completeLine)good.copyOf() else null
                if(completeLine && ownStrict!=null) {
                    val seeds=strokeIds.indices.filter { good[strokeIds[it]] }.toSet()
                    val selected=FreeTextLineGeometry.select(strokes,ownStrict,neuralSupport,neighbors,seeds)
                    if(selected.isNotEmpty()) {
                        good.fill(false)
                        selected.forEach { good[strokeIds[it]]=true }
                    }
                }
                fun bounds(keep:BooleanArray):OrientedBox? {
                    var left=w;var right=0;var top=h;var bottom=0;var ink=0
                    ids.forEachIndexed { i,id->if(id in keep.indices && keep[id]) {
                        val x=i%w;val y=i/w;left=min(left,x);right=max(right,x);top=min(top,y);bottom=max(bottom,y);ink++
                    } }
                    if(ink<max(10.0,h*w*.00025) || right-left<2 || (bottom-top<3 && right-left<8))return null
                    val px=max(2f,(bottom-top)*.04f)
                    val py=max(max(2f,(bottom-top)*.04f),(min(22f,h*.6f)-(bottom-top))*.5f)
                    val x=((left+right)*.5f/(w-1)-.5f)*region.width
                    val y=((top+bottom)*.5f/(h-1)-.5f)*region.height
                    return OrientedBox(region.centerX+x*cos(region.angle)-y*sin(region.angle),
                        region.centerY+x*sin(region.angle)+y*cos(region.angle),
                        (right-left+2*px)/(w-1)*region.width,(bottom-top+2*py)/(h-1)*region.height,region.angle,.65f)
                }
                val result=bounds(good)
                if(result!=null && legacy!=null && ownStrict!=null) {
                    val previous=bounds(legacy)
                    if(!FreeTextLineGeometry.safeExtension(previous,result,ownStrict,neighbors))return previous
                }
                return result
            } finally { centers.release();stats.release();labels.release();mask.release() }
        }
    }
}
