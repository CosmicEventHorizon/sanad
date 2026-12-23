package com.sanad.app.infrastructure.ocr

import kotlin.math.abs
import kotlin.math.hypot

/** Keep template sizes, but follow local paper deformation measured by printed labels. */
internal object LocalFormGeometry {
    fun locate(reference: OrientedBox, references: Map<Int, OrientedBox>, observed: Map<Int, OrientedBox>): OrientedBox {
        data class Offset(val dx: Float, val dy: Float, val distance: Float, val box: OrientedBox)
        val neighbors = observed.mapNotNull { (id, rawBox) ->
            val box = HandwritingFieldMatcher.alignReadingAxis(rawBox, 0f)
            val expected = references[id] ?: return@mapNotNull null
            val dx = box.centerX - expected.centerX; val dy = box.centerY - expected.centerY
            if (box.confidence < .45f || abs(dx) > 180f || abs(dy) > 180f ||
                box.width / expected.width !in .3f..3f || box.height / expected.height !in .3f..3f) return@mapNotNull null
            Offset(dx, dy, hypot(reference.centerX-expected.centerX, reference.centerY-expected.centerY), box)
        }.sortedBy { it.distance }.take(5)
        if (neighbors.isEmpty()) return reference
        val medianX = neighbors.map { it.dx }.sorted()[neighbors.size/2]
        val medianY = neighbors.map { it.dy }.sorted()[neighbors.size/2]
        val own = neighbors.firstOrNull { it.box.classId == reference.classId }
        if (own != null && hypot(own.dx-medianX, own.dy-medianY) <= 50f) {
            return reference.copy(centerX=reference.centerX+own.dx, centerY=reference.centerY+own.dy,
                angle=own.box.angle, confidence=own.box.confidence)
        }
        return reference.copy(centerX=reference.centerX+medianX, centerY=reference.centerY+medianY)
    }
}
