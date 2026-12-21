package com.sanad.app.infrastructure.ocr

import com.sanad.app.infrastructure.ocr.dayone.MobileGrammar
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class SchemaGrammarTest {
    @Test fun everyCanonicalFieldRuleParsesWithoutMissingConfiguration() {
        val root=File("src/main/assets/forms").takeIf { it.exists() } ?: File("app/src/main/assets/forms")
        var count=0
        for(folder in root.listFiles().orEmpty()) {
            val json=JSONObject(File(folder,"grammar.json").readText());val grammar=MobileGrammar(json);val rules=json.getJSONObject("rules")
            for(key in rules.keys()) {
                val rule=rules.getJSONObject(key)
                val raw=when(rule.getString("type")) { "integer","double" -> "12";"boolean" -> "true";"date" -> "2026-12-20";"enum" -> rule.getJSONArray("values").getString(0);else -> "test text" }
                val parsed=grammar.parse(key,raw,.95)
                assertFalse("Missing parsed value: ${folder.name}.$key",parsed.isNull("value"));count++
            }
        }
        assertTrue(count>500)
    }
}
