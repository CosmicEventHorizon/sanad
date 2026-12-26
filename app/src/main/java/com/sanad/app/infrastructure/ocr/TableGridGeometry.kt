package com.sanad.app.infrastructure.ocr

import kotlin.math.*

/** Reconstruct fixed table slots from shared edges and ordered rows/columns, not nearest cells.
 * Only geometry is used: neither OCR strings nor expected answers participate in assignment. */
internal class TableGridGeometry(
    private val reference: Map<Int,OrientedBox>,
    observations: List<OrientedBox>,
    private val labelEvidence: List<Evidence>,
) {
    data class Evidence(val reference:OrientedBox,val observed:OrientedBox,val weight:Float=1f)
    data class Cell(val box:OrientedBox,val observed:Boolean,val table:Int,val row:Int,val column:Int)
    private data class Node(val id:Int,val box:OrientedBox)
    private data class Row(val cells:List<Node>) {
        val height get()=median(cells.map { it.box.height })
        fun yAt(x:Float):Float {
            val sorted=cells.sortedBy { it.box.centerX }
            val right=sorted.indexOfFirst { it.box.centerX>=x }
            if(sorted.size==1) {
                val b=sorted.first().box
                return b.centerY+(x-b.centerX)*tan(b.angle)
            }
            val j=when { right<0->sorted.lastIndex;right==0->1;else->right }
            val a=sorted[j-1].box;val b=sorted[j].box
            return a.centerY+(x-a.centerX)*(b.centerY-a.centerY)/max(1f,b.centerX-a.centerX)
        }
    }
    private data class Table(val nodes:List<Node>,val rows:List<Row>) {
        val left get()=nodes.minOf { it.box.centerX-it.box.width*.5f }
        val right get()=nodes.maxOf { it.box.centerX+it.box.width*.5f }
        val top get()=nodes.minOf { it.box.centerY-it.box.height*.5f }
        val bottom get()=nodes.maxOf { it.box.centerY+it.box.height*.5f }
        val centerX get()=(left+right)*.5f
    }
    private class Union(size:Int) {
        private val parent=IntArray(size) { it }
        fun find(index:Int):Int {
            var i=index
            while(parent[i]!=i) { parent[i]=parent[parent[i]];i=parent[i] }
            return i
        }
        fun join(a:Int,b:Int) { parent[find(b)]=find(a) }
    }
    private data class Vertical(val upper:Int,val lower:Int)
    private val expectedTables=buildTables(reference.map { Node(it.key,it.value) }).filter { it.nodes.size>=4 && it.rows.size>=2 }
    private val actualTables=mergeFragments(buildTables(observations.filter { it.classId==1 && it.width>3 && it.height>3 }
        .mapIndexed { i,b->Node(i,HandwritingFieldMatcher.alignReadingAxis(b,0f)) }),expectedTables)
    private val selected=mutableMapOf<Int,OrientedBox>()
    private val slots=mutableMapOf<Int,Triple<Int,Int,Int>>()
    private val tableEvidence=mutableListOf<Evidence>()
    val cells:Map<Int,Cell>
    val tableCount get()=expectedTables.size
    val observedCount get()=selected.size
    val inferredCount get()=cells.size-selected.size

    init {
        expectedTables.forEachIndexed { t,table->table.rows.forEachIndexed { r,row->row.cells.forEachIndexed { c,node->slots[node.id]=Triple(t,r,c) } } }
        val candidates=expectedTables.flatMapIndexed { i,e->actualTables.mapIndexed { j,a->Triple(tableCost(e,a),i,j) } }.sortedBy { it.first }
        val usedExpected=mutableSetOf<Int>();val usedActual=mutableSetOf<Int>()
        for((cost,i,j) in candidates) {
            if(i in usedExpected || j in usedActual || cost>4.5f)continue
            usedExpected+=i;usedActual+=j
            fitTable(expectedTables[i],actualTables[j])
        }
        tableEvidence.addAll(selected.map { (id,b)->Evidence(reference.getValue(id),b,2f) })
        cells=slots.mapValues { (id,slot)->
            Cell(selected[id] ?: transform(reference.getValue(id)),id in selected,slot.first,slot.second,slot.third)
        }
    }

    /** The fitted mesh also supplies geometry when a label or a cell was missed. */
    fun transform(box:OrientedBox):OrientedBox = warp(box,tableEvidence+labelEvidence)

    private fun tableCost(e:Table,a:Table):Float {
        if(a.nodes.size<2)return 20f
        val evidence=labelEvidence.filter { contains(e,it.reference) }
        val support=if(evidence.isEmpty())0f else evidence.map { distance(a,it.observed)/max(30f,a.bottom-a.top) }.average().toFloat()
        return abs(ln(a.nodes.size.toFloat()/e.nodes.size))*.9f+
            abs(ln(a.rows.size.toFloat()/e.rows.size))*.6f+support*4f
    }

    private fun fitTable(e:Table,a:Table) {
        val ownLabels=labelEvidence.filter { contains(e,it.reference) }
        val rowPairs=align(e.rows.size,a.rows.size,1.8f,1.3f) { i,j->
            val er=e.rows[i];val ar=a.rows[j]
            val ep=(er.yAt(e.centerX)-e.rows.first().yAt(e.centerX))/max(1f,e.rows.last().yAt(e.centerX)-e.rows.first().yAt(e.centerX))
            val ap=(ar.yAt(a.centerX)-a.rows.first().yAt(a.centerX))/max(1f,a.rows.last().yAt(a.centerX)-a.rows.first().yAt(a.centerX))
            val labels=ownLabels.filter { ev->er.cells.any { inside(it.box,ev.reference.centerX,ev.reference.centerY,8f) } }
            val labelCost=if(labels.isEmpty())0f else median(labels.map { ev->
                min(3f,abs(ev.observed.centerY-ar.yAt(ev.observed.centerX))/max(12f,ar.height))
            })
            abs(ep-ap)*5f+abs(er.cells.size-ar.cells.size).toFloat()/max(er.cells.size,ar.cells.size)+labelCost*1.5f
        }
        // Complete rows establish column positions directly. A missing cell never renumbers
        // the remaining cells; subsequent rows use these witnesses to leave explicit gaps.
        val complete=rowPairs.filter { (i,j)->e.rows[i].cells.size==a.rows[j].cells.size }
        for((i,j) in complete)for((en,an) in e.rows[i].cells.zip(a.rows[j].cells))selected[en.id]=an.box
        val frame=listOf(0 to 0,e.rows.lastIndex to a.rows.lastIndex).flatMap { (er,ar)->
            listOf(e.rows[er].cells.first().box to a.rows[ar].cells.first().box,
                e.rows[er].cells.last().box to a.rows[ar].cells.last().box)
        }.map { (en,an)->Evidence(en,an,.15f) }
        val witnesses=selected.map { (id,b)->Evidence(reference.getValue(id),b,2f) }+labelEvidence+frame
        for((i,j) in rowPairs) {
            val er=e.rows[i];val ar=a.rows[j]
            if(er.cells.size==ar.cells.size)continue
            val matches=align(er.cells.size,ar.cells.size,1.7f,1.3f) { x,y->
                val expected=warp(er.cells[x].box,witnesses);val actual=ar.cells[y].box
                abs(actual.centerX-expected.centerX)/max(15f,expected.width)+
                    abs(ln(actual.width/max(1f,expected.width)))*.6f
            }
            for((x,y) in matches)selected[er.cells[x].id]=ar.cells[y].box
        }
    }

    companion object {
        private fun median(values:List<Float>):Float {
            if(values.isEmpty())return 0f
            val s=values.sorted();return (s[(s.size-1)/2]+s[s.size/2])*.5f
        }
        private fun inside(b:OrientedBox,x:Float,y:Float,padding:Float=0f):Boolean {
            val dx=x-b.centerX;val dy=y-b.centerY
            return abs(dx*cos(b.angle)+dy*sin(b.angle))<=b.width*.5f+padding && abs(-dx*sin(b.angle)+dy*cos(b.angle))<=b.height*.5f+padding
        }
        private fun contains(t:Table,b:OrientedBox)=b.centerX in t.left-12..t.right+12 && b.centerY in t.top-12..t.bottom+12
        private fun distance(t:Table,b:OrientedBox)=hypot(max(0f,max(t.left-b.centerX,b.centerX-t.right)),max(0f,max(t.top-b.centerY,b.centerY-t.bottom)))

        private fun horizontal(a:OrientedBox,b:OrientedBox):Boolean {
            val (l,r)=if(a.centerX<b.centerX)a to b else b to a
            val angle=(l.angle+r.angle)*.5f
            val dx=l.centerX+cos(l.angle)*l.width*.5f-r.centerX+cos(r.angle)*r.width*.5f
            val dy=l.centerY+sin(l.angle)*l.width*.5f-r.centerY+sin(r.angle)*r.width*.5f
            return abs(dx*cos(angle)+dy*sin(angle))<max(8f,min(l.height,r.height)*.45f) &&
                abs(-dx*sin(angle)+dy*cos(angle))<max(8f,min(l.height,r.height)*.65f)
        }
        private fun vertical(a:OrientedBox,b:OrientedBox):Boolean {
            val angle=b.angle-a.angle;val w=abs(cos(angle))*b.width+abs(sin(angle))*b.height
            val h=abs(sin(angle))*b.width+abs(cos(angle))*b.height
            val dx=b.centerX-a.centerX;val dy=b.centerY-a.centerY
            val x=dx*cos(a.angle)+dy*sin(a.angle);val y=-dx*sin(a.angle)+dy*cos(a.angle)
            val overlap=max(0f,min(a.width*.5f,x+w*.5f)-max(-a.width*.5f,x-w*.5f))
            return abs(abs(y)-(a.height+h)*.5f)<max(7f,min(a.height,h)*.24f) && overlap>min(a.width,w)*.4f
        }

        private fun buildTables(nodes:List<Node>):List<Table> {
            if(nodes.isEmpty())return emptyList()
            val components=Union(nodes.size);val rows=Union(nodes.size);val edges=mutableListOf<Vertical>()
            for(i in nodes.indices)for(j in 0 until i) {
                val a=nodes[i].box;val b=nodes[j].box
                val h=horizontal(a,b);val v=vertical(a,b)&&vertical(b,a)
                if(h||v)components.join(i,j)
                if(h)rows.join(i,j)
                if(v)edges.add(if(a.centerY<b.centerY)Vertical(i,j) else Vertical(j,i))
            }
            // A missed cell can split a row into two segments. Common rows immediately
            // above/below establish that the disjoint segments still share one row index.
            repeat(4) {
                val links=mutableMapOf<Pair<Boolean,Int>,MutableSet<Int>>()
                for(edge in edges) {
                    val a=rows.find(edge.upper);val b=rows.find(edge.lower)
                    if(a==b)continue
                    links.getOrPut(true to a) { mutableSetOf() }.add(b)
                    links.getOrPut(false to b) { mutableSetOf() }.add(a)
                }
                for(group in links.values)for(a0 in group)for(b0 in group) {
                    val a=rows.find(a0);val b=rows.find(b0)
                    if(a==b)continue
                    val aa=nodes.indices.filter { rows.find(it)==a };val bb=nodes.indices.filter { rows.find(it)==b }
                    val left=max(aa.minOf { nodes[it].box.centerX-nodes[it].box.width*.5f },bb.minOf { nodes[it].box.centerX-nodes[it].box.width*.5f })
                    val right=min(aa.maxOf { nodes[it].box.centerX+nodes[it].box.width*.5f },bb.maxOf { nodes[it].box.centerX+nodes[it].box.width*.5f })
                    if(right-left<8f)rows.join(a,b)
                }
            }
            return nodes.indices.groupBy { components.find(it) }.values.map { component ->
                val grouped=component.groupBy { rows.find(it) }
                val successors=grouped.keys.associateWith { mutableSetOf<Int>() }
                val incoming=grouped.keys.associateWith { 0 }.toMutableMap()
                for(edge in edges) {
                    val a=rows.find(edge.upper);val b=rows.find(edge.lower)
                    if(a!=b && a in successors && b in incoming && successors.getValue(a).add(b))incoming[b]=incoming.getValue(b)+1
                }
                val remaining=grouped.keys.toMutableSet();val ordered=mutableListOf<Row>()
                while(remaining.isNotEmpty()) {
                    val eligible=remaining.filter { incoming.getValue(it)==0 }.ifEmpty { remaining.toList() }
                    val next=eligible.minBy { id->grouped.getValue(id).map { nodes[it].box.centerY }.average() }
                    ordered.add(Row(grouped.getValue(next).map { nodes[it] }.sortedBy { it.box.centerX }))
                    remaining.remove(next);successors.getValue(next).forEach { incoming[it]=incoming.getValue(it)-1 }
                }
                Table(component.map { nodes[it] },ordered)
            }.sortedBy { it.top }
        }

        /** Missing an entire row/column can disconnect the observed edge graph. Join
         * compatible fragments only when a fixed reference table has capacity for them. */
        private fun mergeFragments(input:List<Table>,expected:List<Table>):List<Table> {
            val tables=input.toMutableList()
            var changed=true
            while(changed) {
                changed=false
                search@ for(i in tables.indices)for(j in i+1 until tables.size) {
                    val a=tables[i];val b=tables[j]
                    if(a.nodes.size<2 || b.nodes.size<2)continue
                    val aw=median(a.nodes.map { it.box.width });val bw=median(b.nodes.map { it.box.width })
                    val ah=median(a.nodes.map { it.box.height });val bh=median(b.nodes.map { it.box.height })
                    if(max(aw,bw)/max(1f,min(aw,bw))>1.8f || max(ah,bh)/max(1f,min(ah,bh))>1.8f)continue
                    val colsA=a.rows.maxOf { it.cells.size };val colsB=b.rows.maxOf { it.cells.size }
                    val sameColumns=colsA==colsB && abs(a.left-b.left)<min(aw,bw)*.4f && abs(a.right-b.right)<min(aw,bw)*.4f
                    val verticalGap=max(a.top,b.top)-min(a.bottom,b.bottom)
                    val vertical=sameColumns && verticalGap in -min(ah,bh)*.3f..max(ah,bh)*3f && expected.any {
                        it.nodes.size>=a.nodes.size+b.nodes.size && it.rows.size>=a.rows.size+b.rows.size && it.rows.maxOf { r->r.cells.size }==colsA
                    }
                    val horizontalGap=max(a.left,b.left)-min(a.right,b.right)
                    val sameRows=a.rows.size==b.rows.size && a.rows.indices.all { r->
                        abs(a.rows[r].yAt((a.centerX+b.centerX)*.5f)-b.rows[r].yAt((a.centerX+b.centerX)*.5f))<min(ah,bh)*.5f
                    }
                    val horizontal=sameRows && horizontalGap in -min(aw,bw)*.2f..max(aw,bw)*3f && expected.any {
                        it.nodes.size>=a.nodes.size+b.nodes.size && it.rows.size>=a.rows.size && it.rows.maxOf { r->r.cells.size }>=colsA+colsB
                    }
                    if(!vertical && !horizontal)continue
                    val rows=if(vertical)(a.rows+b.rows).sortedBy { it.yAt((a.centerX+b.centerX)*.5f) }
                        else a.rows.zip(b.rows).map { (x,y)->Row((x.cells+y.cells).sortedBy { it.box.centerX }) }
                    tables[i]=Table(a.nodes+b.nodes,rows);tables.removeAt(j);changed=true;break@search
                }
            }
            return tables
        }

        /** Monotone sequence alignment with missing/extra slots, preserving every fixed index. */
        private fun align(n:Int,m:Int,missing:Float,extra:Float,cost:(Int,Int)->Float):List<Pair<Int,Int>> {
            val dp=Array(n+1) { FloatArray(m+1) };val move=Array(n+1) { ByteArray(m+1) }
            for(i in 1..n) { dp[i][0]=i*missing;move[i][0]=1 }
            for(j in 1..m) { dp[0][j]=j*extra;move[0][j]=2 }
            for(i in 1..n)for(j in 1..m) {
                val same=dp[i-1][j-1]+cost(i-1,j-1);val skipExpected=dp[i-1][j]+missing;val skipActual=dp[i][j-1]+extra
                when { same<=skipExpected && same<=skipActual->{ dp[i][j]=same;move[i][j]=0 }
                    skipExpected<=skipActual->{ dp[i][j]=skipExpected;move[i][j]=1 }
                    else->{ dp[i][j]=skipActual;move[i][j]=2 } }
            }
            var i=n;var j=m;val pairs=mutableListOf<Pair<Int,Int>>()
            while(i>0 || j>0)when(move[i][j].toInt()) {
                0->{ pairs.add(i-1 to j-1);i--;j-- }
                1->i--
                else->j--
            }
            return pairs.asReversed()
        }

        /** Smooth local affine mesh from observed cell/label pairs. Handles scale, rotation
         * and local paper bending; sparse evidence degrades to a regularized best fit. */
        private fun warp(box:OrientedBox,evidence:List<Evidence>):OrientedBox {
            if(evidence.isEmpty())return box.copy(confidence=.2f)
            val nearest=evidence.sortedBy { hypot(it.reference.centerX-box.centerX,it.reference.centerY-box.centerY) }.take(12)
            val scale=max(40f,median(nearest.map { hypot(it.reference.centerX-box.centerX,it.reference.centerY-box.centerY) }))
            fun fit(points:List<Evidence>):Pair<DoubleArray,DoubleArray> {
                val matrix=Array(3) { DoubleArray(3) };val x=DoubleArray(3);val y=DoubleArray(3)
                var total=0.0;var sx=0.0;var sy=0.0;var rotation=0.0
                for(p in points) {
                    val dx=(p.reference.centerX-box.centerX)/scale;val dy=(p.reference.centerY-box.centerY)/scale
                    val f=doubleArrayOf(1.0,dx.toDouble(),dy.toDouble());val weight=p.weight/(1.0+dx*dx+dy*dy)
                    total+=weight;sx+=weight*p.observed.width/max(1f,p.reference.width);sy+=weight*p.observed.height/max(1f,p.reference.height)
                    rotation+=weight*(p.observed.angle-p.reference.angle)
                    for(i in 0..2) {
                        x[i]+=weight*f[i]*(p.observed.centerX-p.reference.centerX);y[i]+=weight*f[i]*(p.observed.centerY-p.reference.centerY)
                        for(j in 0..2)matrix[i][j]+=weight*f[i]*f[j]
                    }
                }
                val angle=rotation/max(.001,total);sx/=max(.001,total);sy/=max(.001,total)
                val ridge=max(.0001,total*.002)
                matrix[1][1]+=ridge;matrix[2][2]+=ridge
                x[1]+=ridge*(sx*cos(angle)-1)*scale;x[2]+=ridge*(-sy*sin(angle))*scale
                y[1]+=ridge*(sx*sin(angle))*scale;y[2]+=ridge*(sy*cos(angle)-1)*scale
                return solve(matrix,x) to solve(matrix,y)
            }
            var (x,y)=fit(nearest)
            val errors=nearest.map { p->
                val dx=(p.reference.centerX-box.centerX)/scale;val dy=(p.reference.centerY-box.centerY)/scale
                hypot((p.observed.centerX-p.reference.centerX-x[0]-x[1]*dx-x[2]*dy).toFloat(),
                    (p.observed.centerY-p.reference.centerY-y[0]-y[1]*dx-y[2]*dy).toFloat())
            }
            val threshold=max(12f,median(errors)*2.5f)
            val retained=nearest.filterIndexed { i,_->errors[i]<=threshold }
            if(retained.size>=3 && retained.size<nearest.size) { val fitted=fit(retained);x=fitted.first;y=fitted.second }
            val a=1+x[1]/scale;val b=x[2]/scale;val c=y[1]/scale;val d=1+y[2]/scale
            val ux=cos(box.angle);val uy=sin(box.angle);val vx=-uy;val vy=ux
            val width=box.width*hypot(a*ux+b*uy,c*ux+d*uy);val height=box.height*hypot(a*vx+b*vy,c*vx+d*vy)
            val result=box.copy(centerX=box.centerX+x[0].toFloat(),centerY=box.centerY+y[0].toFloat(),
                width=width.toFloat().coerceIn(box.width*.2f,box.width*5f),height=height.toFloat().coerceIn(box.height*.2f,box.height*5f),
                angle=atan2(c*ux+d*uy,a*ux+b*uy).toFloat(),confidence=min(.65f,nearest.maxOf { it.observed.confidence }))
            return if(listOf(result.centerX,result.centerY,result.width,result.height,result.angle).all { it.isFinite() })result else box.copy(confidence=.2f)
        }
        private fun solve(matrix:Array<DoubleArray>,target:DoubleArray):DoubleArray {
            val a=Array(3) { r->DoubleArray(4) { c->if(c==3)target[r] else matrix[r][c] } }
            for(i in 0..2) {
                val pivot=(i..2).maxBy { abs(a[it][i]) };val old=a[i];a[i]=a[pivot];a[pivot]=old
                if(abs(a[i][i])<1e-10)continue
                val divisor=a[i][i];for(c in i..3)a[i][c]/=divisor
                for(r in 0..2)if(r!=i) { val f=a[r][i];for(c in i..3)a[r][c]-=f*a[i][c] }
            }
            return DoubleArray(3) { if(a[it][it]==0.0)0.0 else a[it][3] }
        }
    }
}
