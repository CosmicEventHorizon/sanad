package com.sanad.app.infrastructure.ocr

import com.sanad.app.domain.schema.SchemaFields
import org.junit.Assert.*
import org.junit.Test

class EnumCanonicalizationTest {
    @Test fun aliasesKeepLowercaseSchemaSpelling() {
        for((key,input,expected) in listOf(
            Triple("facility_mobility","mobile","mobile"),
            Triple("facility_mobility","MOBILE","mobile"),
            Triple("facility_mobility","fixe","fixed"),
            Triple("health_facility_type","autre","other"),
            Triple("health_facility_type","CSU","csu"),
        )) {
            val result=FormFieldValidation.check("RecordDetails",key,input)
            assertFalse(result.malformed);assertEquals(expected,result.value)
        }
    }
    @Test fun everyEnumValueRetainsExactSchemaSpellingRegardlessOfInputCase() {
        for((form,types) in SchemaFields.types) {
            val rules=FieldRuleCatalog.configuration(form).getJSONObject("rules")
            for((key,type) in types.filterValues { it=="ENUM" }) {
                val allowed=rules.getJSONObject(key).getJSONArray("values")
                for(index in 0 until allowed.length()) {
                    val canonical=allowed.getString(index)
                    for(input in listOf(canonical,canonical.lowercase(java.util.Locale.ROOT),canonical.uppercase(java.util.Locale.ROOT))) {
                        val result=FormFieldValidation.check(form,key,input)
                        assertFalse("$form.$key=$input ${result.issues}",result.malformed)
                        assertEquals("$form.$key",canonical,result.value)
                    }
                }
            }
        }
    }
    @Test fun unknownOptionIsStillRejected() {
        assertTrue(FormFieldValidation.check("RecordDetails","facility_mobility","anything").malformed)
    }
}
