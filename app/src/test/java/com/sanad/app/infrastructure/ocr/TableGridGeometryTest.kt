package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test
import org.json.JSONObject
import kotlin.math.*

class TableGridGeometryTest {
    private fun grid(rows:Int=5,cols:Int=4,x:Float=0f,y:Float=0f)=(0 until rows*cols).associateWith { i->
        OrientedBox(x+(i%cols)*90f+45f,y+(i/cols)*40f+20f,90f,40f,0f,.95f,1)
    }
    private fun bend(b:OrientedBox):OrientedBox {
        val slope=-.15f+.0004f*b.centerX
        return b.copy(centerX=b.centerX+20f,centerY=b.centerY+30f-.15f*b.centerX+.0002f*b.centerX*b.centerX,
            width=b.width*sqrt(1+slope*slope),angle=atan(slope))
    }
    private fun labels(reference:Map<Int,OrientedBox>,cols:Int=4)=reference.filterKeys { it%cols==0 }.values.map {
        TableGridGeometry.Evidence(it,bend(it))
    }
    @Test fun bentTableUsesFixedRowAndColumnOrderAndIgnoresBackground() {
        val reference=grid();val observed=reference.mapValues { bend(it.value) }
        val geometry=TableGridGeometry(reference,observed.values.shuffled(java.util.Random(3))+
            OrientedBox(1500f,10f,120f,40f,0f,.99f,1),labels(reference))
        assertEquals(1,geometry.tableCount);assertEquals(20,geometry.observedCount)
        for((id,box) in observed) {
            val cell=geometry.cells.getValue(id)
            assertTrue(cell.observed);assertEquals(id/4,cell.row);assertEquals(id%4,cell.column)
            assertEquals(box.centerX,cell.box.centerX,.01f);assertEquals(box.centerY,cell.box.centerY,.01f)
        }
    }
    @Test fun missingCellKeepsItsSlotAndDoesNotShiftLaterColumns() {
        val reference=grid();val observed=reference.filterKeys { it!=10 }.mapValues { bend(it.value) }
        val geometry=TableGridGeometry(reference,observed.values.toList(),labels(reference))
        assertEquals(20,geometry.cells.size);assertEquals(19,geometry.observedCount)
        assertFalse(geometry.cells.getValue(10).observed)
        assertEquals(bend(reference.getValue(10)).centerX,geometry.cells.getValue(10).box.centerX,4f)
        assertEquals(bend(reference.getValue(10)).centerY,geometry.cells.getValue(10).box.centerY,4f)
        for((id,b) in observed)assertEquals("Cell $id",b.centerX,geometry.cells.getValue(id).box.centerX,.01f)
    }
    @Test fun missingWholeRowCombinesTheRemainingFragments() {
        val reference=grid();val observed=reference.filterKeys { it/4!=2 }.mapValues { bend(it.value) }
        val geometry=TableGridGeometry(reference,observed.values.toList(),labels(reference))
        assertEquals(16,geometry.observedCount);assertEquals(4,geometry.inferredCount)
        for((id,b) in observed)assertEquals("Cell $id",b.centerY,geometry.cells.getValue(id).box.centerY,.01f)
    }
    @Test fun noCellDetectionsUsesLabelsToInferEveryFixedSlot() {
        val reference=grid();val evidence=reference.values.map { TableGridGeometry.Evidence(it,bend(it)) }
        val geometry=TableGridGeometry(reference,emptyList(),evidence)
        assertEquals(20,geometry.inferredCount);assertEquals(0,geometry.observedCount)
        for((id,b) in reference) {
            assertEquals(bend(b).centerX,geometry.cells.getValue(id).box.centerX,2f)
            assertEquals(bend(b).centerY,geometry.cells.getValue(id).box.centerY,3f)
        }
    }
    @Test fun missingWholeColumnDoesNotRenumberTheRemainingColumns() {
        val reference=grid();val observed=reference.filterKeys { it%4!=2 }.mapValues { bend(it.value) }
        val geometry=TableGridGeometry(reference,observed.values.toList(),reference.values.map { TableGridGeometry.Evidence(it,bend(it)) })
        assertEquals(15,geometry.observedCount);assertEquals(5,geometry.inferredCount)
        for((id,b) in observed)assertEquals("Cell $id",b.centerX,geometry.cells.getValue(id).box.centerX,.01f)
    }
    @Test fun incompleteEvidenceStillProducesEveryFixedCell() {
        val reference=grid();val observed=reference.filterKeys { it in setOf(0,1,4,5,12,13,16,17) }.values.map(::bend)
        val geometry=TableGridGeometry(reference,observed,labels(reference))
        assertEquals(20,geometry.cells.size)
        assertTrue(geometry.cells.values.all { listOf(it.box.centerX,it.box.centerY,it.box.width,it.box.height).all(Float::isFinite) })
    }
    @Test fun multipleTablesKeepIndependentIndices() {
        val reference=grid(3,3)+grid(4,5,500f,350f).mapKeys { it.key+100 }
        val geometry=TableGridGeometry(reference,reference.values.map(::bend),reference.values.map { TableGridGeometry.Evidence(it,bend(it)) })
        assertEquals(2,geometry.tableCount);assertEquals(29,geometry.observedCount)
        for((id,b) in reference)assertEquals(bend(b).centerY,geometry.cells.getValue(id).box.centerY,.01f)
    }
    @Test fun motherHistoryKeepsAllFourFixedTablesWithMissingDetections() {
        val layout=JSONObject(checkNotNull(javaClass.getResource("/geometry/mother-history-tables.json")).readText()).getJSONArray("outlines")
        val expected=(0 until layout.length()).map { layout.getJSONObject(it) }.filter { it.getInt("class_id")==1 }.mapIndexed { id,o->
            val p=o.getJSONArray("points");val x=(0..3).map { p.getJSONArray(it).getDouble(0).toFloat() };val y=(0..3).map { p.getJSONArray(it).getDouble(1).toFloat() }
            id to OrientedBox(x.average().toFloat(),y.average().toFloat(),x.max()-x.min(),y.max()-y.min(),0f,1f,1)
        }.toMap()
        val model=TableGridGeometry(expected,emptyList(),emptyList())
        assertEquals(4,model.tableCount);assertEquals(91,model.cells.size);assertEquals(91,model.inferredCount)
        val rows=model.cells.values.groupBy { it.table }.values.map { cells->cells.maxOf { it.row }+1 }.sorted()
        assertEquals(listOf(2,5,6,7),rows)
    }
    @Test fun realCurvedPageGeometryPreservesRowAndVisitLabelMembership() {
        val fixture=JSONObject(checkNotNull(javaClass.getResource("/geometry/curved-table.json")).readText())
        fun box(o:JSONObject)=OrientedBox(o.getDouble("cx").toFloat(),o.getDouble("cy").toFloat(),o.getDouble("width").toFloat(),
            o.getDouble("height").toFloat(),o.optDouble("angle",0.0).toFloat(),o.optDouble("confidence",1.0).toFloat(),1)
        val expected=fixture.getJSONArray("reference").let { a->(0 until a.length()).associateWith { box(a.getJSONObject(it)) } }
        val observed=fixture.getJSONArray("observed").let { a->(0 until a.length()).map { box(a.getJSONObject(it)) } }
        val evidence=fixture.getJSONArray("labels").let { a->(0 until a.length()).map { a.getJSONObject(it).let { o->
            TableGridGeometry.Evidence(box(o.getJSONObject("reference")),box(o.getJSONObject("observed")))
        } } }
        val geometry=TableGridGeometry(expected,observed,evidence)
        assertEquals(1,geometry.tableCount);assertEquals(354,geometry.observedCount);assertEquals(0,geometry.inferredCount)
        fun contains(b:OrientedBox,x:Float,y:Float):Boolean {
            val dx=x-b.centerX;val dy=y-b.centerY
            return abs(dx*cos(b.angle)+dy*sin(b.angle))<b.width*.5f+3 && abs(-dx*sin(b.angle)+dy*cos(b.angle))<b.height*.5f+3
        }
        for(ev in evidence) {
            val cell=expected.entries.firstOrNull { contains(it.value,ev.reference.centerX,ev.reference.centerY) } ?: continue
            assertTrue("Printed label must remain in its indexed cell: $cell",contains(geometry.cells.getValue(cell.key).box,ev.observed.centerX,ev.observed.centerY))
        }
    }
}
