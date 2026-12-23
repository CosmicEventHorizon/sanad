package com.sanad.app.infrastructure.ocr

import org.junit.Assert.assertEquals
import org.junit.Test

class LocalFormGeometryTest {
    private fun box(id: Int, x: Float, y: Float) = OrientedBox(x,y,100f,20f,0f,.9f,id)
    @Test fun followsPrintedRowsWithoutRescalingCellsToDetectorWidths() {
        val references=(0..4).associateWith { box(it,100f,100f+it*80f) }
        val observed=references.mapValues { (_,b)->b.copy(centerY=b.centerY+35f,width=130f) }
        val result=LocalFormGeometry.locate(references.getValue(2),references,observed)
        assertEquals(295f,result.centerY,.001f)
        assertEquals(100f,result.width,.001f)
    }
    @Test fun missingLabelUsesNearbyDeformationAndRejectsWrongDetection() {
        val references=(0..4).associateWith { box(it,100f,100f+it*80f) }
        val observed=references.filterKeys { it!=2 }.mapValues { (_,b)->b.copy(centerY=b.centerY+25f) }.toMutableMap()
        observed[0]=observed.getValue(0).copy(centerX=900f)
        assertEquals(285f,LocalFormGeometry.locate(references.getValue(2),references,observed).centerY,.001f)
    }
}
