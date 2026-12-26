package com.sanad.app.infrastructure.ocr

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class StructureGeometryTest {
    @Test fun tableReconstructionDoesNotRescaleNonTableFields() {
        assertFreeTextGeometry(JSONObject().put("outlines",JSONArray()),false)
    }

    @Test fun tableReconstructionDoesNotMoveFreeTextOutsideTheTable() {
        val outlines=JSONArray()
        repeat(4) { i->
            val x=(i%2)*100;val y=(i/2)*50
            outlines.put(JSONObject().put("class_id",1).put("points",JSONArray().put(JSONArray(listOf(x,y)))
                .put(JSONArray(listOf(x+100,y))).put(JSONArray(listOf(x+100,y+50))).put(JSONArray(listOf(x,y+50)))))
        }
        assertFreeTextGeometry(JSONObject().put("outlines",outlines),true)
    }

    private fun assertFreeTextGeometry(layout:JSONObject,hasTable:Boolean) {
        val canonical=floatArrayOf(.1f,.1f,.2f,.12f)
        val expected=OrientedBox(.15f*1654f,.11f*2339f,.1f*1654f,.02f*2339f,0f,1f,7)
        val observed=expected.copy(centerX=expected.centerX+10,centerY=expected.centerY+20,
            width=expected.width*1.5f,height=expected.height*1.2f)
        val geometry=StructureGeometry(layout,emptyList(),
            mapOf(7 to expected),mapOf(7 to observed),0f,0f)
        val located=geometry.region(canonical,floatArrayOf(0f,0f,1f,1f))
        assertEquals(hasTable,geometry.hasEvidence)
        assertEquals(expected.centerX+10,located.box.centerX,.001f)
        assertEquals(expected.centerY+20,located.box.centerY,.001f)
        assertEquals(expected.width,located.box.width,.001f)
        assertEquals(expected.height,located.box.height,.001f)
    }
}
