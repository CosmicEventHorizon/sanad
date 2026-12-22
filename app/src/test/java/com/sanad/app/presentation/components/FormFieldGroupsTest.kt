package com.sanad.app.presentation.components

import com.sanad.app.domain.schema.SchemaFields
import org.junit.Assert.*
import org.junit.Test

class FormFieldGroupsTest {
    @Test fun everyEditableFieldAppearsExactlyOnceAcrossAllEightForms() {
        for((form,types) in SchemaFields.types) {
            val groups=FormFieldGroups.build(form,types.keys)
            val actual=groups.flatMap { it.allKeys }
            val expected=types.keys.filter { it!="cin" && !FormFieldGroups.structural(it) }
            assertEquals(form,expected.toSet(),actual.toSet())
            assertEquals("Duplicate fields in $form",actual.size,actual.toSet().size)
            fun identifiers(items: List<FormFieldGroup>): List<String> = items.flatMap { listOf(it.id)+identifiers(it.children) }
            val ids=identifiers(groups)
            assertEquals("Duplicate groups in $form",ids.size,ids.toSet().size)
        }
    }
    @Test fun pregnancyKeepsNineIndependentVisitsWithSmallClinicalSections() {
        val groups=FormFieldGroups.build("Pregnancy",SchemaFields.types.getValue("Pregnancy").keys)
        val visits=groups.filter { it.id.startsWith("PregnancyVisit[") }
        assertEquals(9,visits.size)
        visits.forEachIndexed { index,visit ->
            assertEquals(index+1,visit.number)
            assertTrue(visit.children.size>=5)
            assertTrue(visit.children.all { it.keys.size<=7 })
            assertTrue(visit.allKeys.all { it.startsWith("PregnancyVisit[$index].") })
        }
    }
    @Test fun futureFieldsStayAccessibleAndRowLabelsLoseOnlyTechnicalPrefixes() {
        val groups=FormFieldGroups.build("RecordDetails",listOf("region","future_field"))
        assertTrue(groups.any { "future_field" in it.allKeys })
        assertEquals("Weight kg",readableFieldLabel("PregnancyVisit[0].weight_kg"))
        assertEquals("T.A. systolique",readableFieldLabel("PregnancyVisit[0].systolic_bp_mmhg","T.A. systolique"))
    }
}
