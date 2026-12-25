package com.sanad.app.infrastructure.ocr

import org.junit.Assert.*
import org.junit.Test

class OutlineEvidenceTest {
    @Test fun unregisteredRelativeLabelFindsAnActualCheckbox() {
        val label=OrientedBox(200f,300f,100f,30f,.2f,.9f)
        val relative=floatArrayOf(1.2f,0f,1.5f,1f)
        val expected=OutlineEvidence.relative(label,relative)
        val observed=expected.copy(centerX=expected.centerX+3,width=28f,height=29f,classId=0,confidence=.8f)
        val found=checkNotNull(OutlineEvidence.locate(label,relative,listOf(observed),true))
        assertEquals(observed.centerX,found.box.centerX,0f);assertTrue(found.box.width>observed.width)
        assertTrue(found.confidence<=.5f)
    }
    @Test fun anUnrelatedSquareOrEnclosingTableCannotBecomeTheField() {
        val label=OrientedBox(100f,100f,100f,30f,0f,.9f)
        val relative=floatArrayOf(1f,0f,2f,1f)
        val far=OrientedBox(600f,600f,30f,30f,0f,.9f,0)
        assertNull(OutlineEvidence.locate(label,relative,listOf(far),true))
        val enclosing=OrientedBox(200f,120f,1000f,1000f,0f,.9f,1)
        assertNull(OutlineEvidence.locate(label,relative,listOf(enclosing),false))
    }
    @Test fun aCellContainingItsPrintedLabelIsNotAHandwritingCrop() {
        val label=OrientedBox(100f,100f,100f,30f,0f,.9f)
        val relative=floatArrayOf(.6f,0f,2f,1f)
        val cell=OrientedBox(140f,100f,200f,35f,0f,.9f,1)
        assertNull(OutlineEvidence.locate(label,relative,listOf(cell),false))
        val isolated=OrientedBox(220f,100f,130f,35f,0f,.9f,1)
        assertNotNull(OutlineEvidence.locate(label,relative,listOf(isolated),false))
    }
}
