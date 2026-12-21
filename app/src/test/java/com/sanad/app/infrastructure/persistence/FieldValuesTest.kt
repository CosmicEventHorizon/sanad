package com.sanad.app.infrastructure.persistence
import com.sanad.app.infrastructure.persistence.repository.FieldValues
import com.sanad.app.infrastructure.persistence.database.LegacyFields
import com.sanad.app.domain.schema.FormType
import org.junit.Assert.*
import org.junit.Test
class FieldValuesTest {
 @Test fun blankIsDifferentFromFalseOrZero() { val v=FieldValues(mapOf("blank" to "", "false" to "false", "zero" to "0")); assertNull(v.boolean("blank"));assertEquals(false,v.boolean("false"));assertEquals(0L,v.integer("zero")) }
 @Test fun datesAndArabicDigitsAreNormalizedWithoutGuessing() { val v=FieldValues(mapOf("date" to "٣٠/٠١/٢٠٢٦","weight" to "٣٫٥"));assertEquals("2026-01-30",v.date("date"));assertEquals(3.5,v.decimal("weight")!!,0.0) }
 @Test(expected=IllegalStateException::class) fun invalidCalendarDateRequiresCorrection() { FieldValues(mapOf("date" to "31/02/2026")).date("date") }
 @Test(expected=IllegalArgumentException::class) fun arbitraryBooleanIsNeverCoerced() { FieldValues(mapOf("flag" to "some text")).boolean("flag") }
 @Test fun compatibilityBridgeSplitsChecksAndRenamesChildKeys() { val data=LegacyFields.convert(FormType.Delivery,mapOf("instrument" to "FORCEPS,VACUUM","patient_full_name" to "Amina"));assertEquals("true",data["instruments_forceps"]);assertEquals("true",data["instruments_vacuum"]);assertEquals("Amina",data["patient_name"])
 val visit=LegacyFields.convert(FormType.Pregnancy,mapOf("visits[2].follow_up_contacted" to "2"));assertEquals("2",visit["PregnancyVisit[2].outreach_visits"]) }
}
