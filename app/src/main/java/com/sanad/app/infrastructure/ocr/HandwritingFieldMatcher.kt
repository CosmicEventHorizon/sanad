package com.sanad.app.infrastructure.ocr

import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.sin

/** Geometry shared by the form-specific anchor and shared handwriting detectors. */
internal data class OrientedBox(
    val centerX: Float,
    val centerY: Float,
    val width: Float,
    val height: Float,
    val angle: Float,
    val confidence: Float,
    val classId: Int = 0,
)

internal fun OrientedBox.axisAlignedBounds(): FloatArray {
    val cosine = kotlin.math.abs(cos(angle)); val sine = kotlin.math.abs(sin(angle))
    val extentWidth = width * cosine + height * sine
    val extentHeight = width * sine + height * cosine
    return floatArrayOf(centerX - extentWidth * 0.5f, centerY - extentHeight * 0.5f,
        centerX + extentWidth * 0.5f, centerY + extentHeight * 0.5f)
}

internal data class AnchoredFieldRegion(
    val fieldId: String,
    val anchor: OrientedBox,
    /** Anchor-local x1, y1, x2, y2. The detected anchor occupies 0..1 on both axes. */
    val region: FloatArray,
    val requireCenterInside: Boolean = false,
    val allowPressurePair: Boolean = false,
    val numeric: Boolean = false,
)

/**
 * Assigns a primary handwriting detection to each field, then encloses compatible word fragments.
 *
 * Relative regions constrain association only. OCR crops always come from the matched handwriting OBB,
 * so errors in the printed-label box do not directly become errors in the final crop.
 */
internal object HandwritingFieldMatcher {
    fun match(fields: List<AnchoredFieldRegion>, handwriting: List<OrientedBox>): Map<String, OrientedBox> {
        if (fields.isEmpty() || handwriting.isEmpty()) return emptyMap()
        val columnCount = handwriting.size + fields.size
        val costs = Array(fields.size) { FloatArray(columnCount) { UNASSIGNED_COST } }
        fields.forEachIndexed { fieldIndex, field ->
            handwriting.forEachIndexed { detectionIndex, detection ->
                costs[fieldIndex][detectionIndex] = associationCost(field, alignReadingAxis(detection, field.anchor.angle))
            }
        }
        handwriting.forEachIndexed { column, detection ->
            val owners = fields.indices.filter { containsCenter(fields[it], detection) }.toSet()
            if (owners.isNotEmpty()) fields.indices.filterNot { it in owners }.forEach { row ->
                costs[row][column] = REJECTED_COST
            }
        }
        val assignment = hungarian(costs)
        val matches = mutableMapOf<String, OrientedBox>()
        val used = mutableSetOf<Int>()
        assignment.forEachIndexed { fieldIndex, column ->
            if (column in handwriting.indices && costs[fieldIndex][column] < UNASSIGNED_COST) {
                matches[fields[fieldIndex].fieldId] = alignReadingAxis(handwriting[column], fields[fieldIndex].anchor.angle)
                used.add(column)
            }
        }
        fields.forEach { field ->
            val primary = matches[field.fieldId] ?: return@forEach
            if (field.requireCenterInside) return@forEach
            val cluster = mutableListOf(primary)
            do {
                var added = false
                handwriting.forEachIndexed { index, candidate ->
                    val normalized = alignReadingAxis(candidate, field.anchor.angle)
                    val ownedElsewhere = fields.any { it.fieldId != field.fieldId && containsCenter(it, candidate) }
                    if (index !in used && !ownedElsewhere && compatibleFragment(field, primary, cluster, normalized)) {
                        cluster.add(normalized)
                        used.add(index)
                        added = true
                    }
                }
            } while (added)
            if (cluster.size > 1) matches[field.fieldId] = encloseFragments(primary, cluster)
        }
        return matches
    }

    fun alignReadingAxis(box: OrientedBox, fieldAngle: Float): OrientedBox {
        var delta = normalizeAngle(box.angle - fieldAngle)
        var width = box.width; var height = box.height
        if (delta > Math.PI / 4) {
            delta -= (Math.PI / 2).toFloat()
            width = box.height; height = box.width
        } else if (delta < -Math.PI / 4) {
            delta += (Math.PI / 2).toFloat()
            width = box.height; height = box.width
        }
        return box.copy(width = width, height = height, angle = fieldAngle + delta)
    }

    private fun containsCenter(field: AnchoredFieldRegion, detection: OrientedBox): Boolean {
        val anchor = field.anchor
        val cosine = cos(anchor.angle); val sine = sin(anchor.angle)
        val dx = detection.centerX - anchor.centerX; val dy = detection.centerY - anchor.centerY
        val x = 0.5f + (dx * cosine + dy * sine) / max(anchor.width, 1f)
        val y = 0.5f + (-dx * sine + dy * cosine) / max(anchor.height, 1f)
        return x >= field.region[0] && x <= field.region[2] && y >= field.region[1] && y <= field.region[3]
    }

    private fun projectedBox(box: OrientedBox, primary: OrientedBox): FloatArray {
        val cosine = cos(box.angle)
        val sine = sin(box.angle)
        val axisCosine = cos(primary.angle)
        val axisSine = sin(primary.angle)
        var x1 = Float.POSITIVE_INFINITY
        var y1 = Float.POSITIVE_INFINITY
        var x2 = Float.NEGATIVE_INFINITY
        var y2 = Float.NEGATIVE_INFINITY
        for (sx in listOf(-0.5f, 0.5f)) for (sy in listOf(-0.5f, 0.5f)) {
            val dx = box.centerX + sx * box.width * cosine - sy * box.height * sine - primary.centerX
            val dy = box.centerY + sx * box.width * sine + sy * box.height * cosine - primary.centerY
            val x = dx * axisCosine + dy * axisSine
            val y = -dx * axisSine + dy * axisCosine
            x1 = minOf(x1, x); y1 = minOf(y1, y)
            x2 = maxOf(x2, x); y2 = maxOf(y2, y)
        }
        return floatArrayOf(x1, y1, x2, y2)
    }

    private fun compatibleFragment(field: AnchoredFieldRegion, primary: OrientedBox, cluster: List<OrientedBox>, candidate: OrientedBox): Boolean {
        val anchor = field.anchor
        val cosine = cos(anchor.angle)
        val sine = sin(anchor.angle)
        val dx = candidate.centerX - anchor.centerX
        val dy = candidate.centerY - anchor.centerY
        val x = 0.5f + (dx * cosine + dy * sine) / max(anchor.width, 1f)
        val y = 0.5f + (-dx * sine + dy * cosine) / max(anchor.height, 1f)
        // Baselines curve in camera photos. Permit a word crossing the search edge,
        // while the owner check above protects neighboring rows/fields.
        val marginX = candidate.height * .5f / max(anchor.width, 1f)
        val marginY = candidate.height * .75f / max(anchor.height, 1f)
        if (x < field.region[0]-marginX || x > field.region[2]+marginX ||
            y < field.region[1]-marginY || y > field.region[3]+marginY) return false
        if (associationCost(field, candidate) >= UNASSIGNED_COST) return false
        val angle = kotlin.math.abs(normalizeAngle(candidate.angle - primary.angle))
        val ratio = candidate.height / max(primary.height, 1f)
        if (angle > Math.PI / 12 || ratio < 0.15f || ratio > 4f || candidate.width / max(candidate.height, 1f) > 60f) return false
        val target = projectedBox(candidate, primary)
        val height = max(primary.height, target[3] - target[1])
        val extents = cluster.map { projectedBox(it, primary) }
        if (extents.none { extent ->
            kotlin.math.abs((target[1]+target[3]-extent[1]-extent[3])*.5f) <= height*.9f
        }) return false
        val left = extents.minOf { it[0] }
        val right = extents.maxOf { it[2] }
        val gap = maxOf(left - target[2], target[0] - right, 0f)
        return gap <= max(4f * height, (field.region[2] - field.region[0]) * anchor.width * 0.12f)
    }

    private fun encloseFragments(primary: OrientedBox, cluster: List<OrientedBox>): OrientedBox {
        val boxes = cluster.map { projectedBox(it, primary) }
        val x1 = boxes.minOf { it[0] }; val y1 = boxes.minOf { it[1] }
        val x2 = boxes.maxOf { it[2] }; val y2 = boxes.maxOf { it[3] }
        val x = (x1 + x2) * 0.5f; val y = (y1 + y2) * 0.5f
        val cosine = cos(primary.angle); val sine = sin(primary.angle)
        return primary.copy(centerX = primary.centerX + x * cosine - y * sine,
            centerY = primary.centerY + x * sine + y * cosine,
            width = x2 - x1, height = y2 - y1, confidence = cluster.minOf { it.confidence })
    }

    private fun associationCost(field: AnchoredFieldRegion, detection: OrientedBox): Float {
        val anchor = field.anchor
        val cosine = cos(anchor.angle)
        val sine = sin(anchor.angle)
        val dx = detection.centerX - anchor.centerX
        val dy = detection.centerY - anchor.centerY
        val localX = 0.5f + (dx * cosine + dy * sine) / max(anchor.width, 1f)
        val localY = 0.5f + (-dx * sine + dy * cosine) / max(anchor.height, 1f)
        val x1 = field.region[0]
        val y1 = field.region[1]
        val x2 = field.region[2]
        val y2 = field.region[3]
        val regionWidth = max(x2 - x1, 0.2f)
        val regionHeight = max(y2 - y1, 0.5f)
        if (detection.height > regionHeight * anchor.height * 3f ||
            detection.width > regionWidth * anchor.width * (if (field.allowPressurePair) 4f else if(field.numeric) 2.5f else 1.5f)) return REJECTED_COST
        val relativeAngle = detection.angle - anchor.angle
        val halfWidth = (kotlin.math.abs(cos(relativeAngle)) * detection.width +
            kotlin.math.abs(sin(relativeAngle)) * detection.height) / (2f * max(anchor.width, 1f))
        if (localX + halfWidth < x1 || localX - halfWidth > x2) return REJECTED_COST
        val outsideX = max(x1 - localX, 0f) + max(localX - x2, 0f)
        val outsideY = max(y1 - localY, 0f) + max(localY - y2, 0f)
        val outside = hypot(outsideX / regionWidth, outsideY / regionHeight)
        if (field.requireCenterInside && outside > 0.05f) return REJECTED_COST
        if (outside > MAX_OUTSIDE_DISTANCE) return REJECTED_COST

        val expectedX = (x1 + x2) * 0.5f
        val expectedY = (y1 + y2) * 0.5f
        val centerDistance = hypot((localX - expectedX) / regionWidth, (localY - expectedY) / regionHeight)
        val orientationDifference = kotlin.math.abs(normalizeAngle(detection.angle - anchor.angle))
        return outside * 3f + centerDistance * 0.35f + orientationDifference * 0.08f + (1f - detection.confidence) * 0.6f
    }

    /** Rectangular Hungarian assignment with one private dummy column per field. */
    private fun hungarian(cost: Array<FloatArray>): IntArray {
        val rows = cost.size
        val columns = cost.first().size
        val rowPotential = FloatArray(rows + 1)
        val columnPotential = FloatArray(columns + 1)
        val matchedRow = IntArray(columns + 1)
        val path = IntArray(columns + 1)
        for (row in 1..rows) {
            matchedRow[0] = row
            var currentColumn = 0
            val minimum = FloatArray(columns + 1) { Float.POSITIVE_INFINITY }
            val used = BooleanArray(columns + 1)
            do {
                used[currentColumn] = true
                val currentRow = matchedRow[currentColumn]
                var delta = Float.POSITIVE_INFINITY
                var nextColumn = 0
                for (column in 1..columns) if (!used[column]) {
                    val reduced = cost[currentRow - 1][column - 1] - rowPotential[currentRow] - columnPotential[column]
                    if (reduced < minimum[column]) {
                        minimum[column] = reduced
                        path[column] = currentColumn
                    }
                    if (minimum[column] < delta) {
                        delta = minimum[column]
                        nextColumn = column
                    }
                }
                for (column in 0..columns) {
                    if (used[column]) {
                        rowPotential[matchedRow[column]] += delta
                        columnPotential[column] -= delta
                    } else minimum[column] -= delta
                }
                currentColumn = nextColumn
            } while (matchedRow[currentColumn] != 0)
            do {
                val previousColumn = path[currentColumn]
                matchedRow[currentColumn] = matchedRow[previousColumn]
                currentColumn = previousColumn
            } while (currentColumn != 0)
        }
        return IntArray(rows) { -1 }.also { result ->
            for (column in 1..columns) if (matchedRow[column] > 0) result[matchedRow[column] - 1] = column - 1
        }
    }

    private fun normalizeAngle(value: Float): Float {
        var angle = value
        while (angle > Math.PI / 2) angle -= Math.PI.toFloat()
        while (angle < -Math.PI / 2) angle += Math.PI.toFloat()
        return angle
    }

    private const val UNASSIGNED_COST = 2.5f
    private const val REJECTED_COST = 10f
    private const val MAX_OUTSIDE_DISTANCE = 0.65f
}
