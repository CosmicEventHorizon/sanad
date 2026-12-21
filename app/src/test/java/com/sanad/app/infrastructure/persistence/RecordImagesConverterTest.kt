package com.sanad.app.infrastructure.persistence
import com.sanad.app.infrastructure.persistence.database.RecordImagesConverter
import org.junit.Assert.*
import org.junit.Test
class RecordImagesConverterTest {
    private val converter=RecordImagesConverter()
    @Test fun nullEmptyAndMultipleReferencesRemainDistinct() {
        assertNull(converter.decode(converter.encode(null)))
        assertEquals(emptyList<String>(),converter.decode(converter.encode(emptyList())))
        val refs=listOf("scans/a/original.jpg","scans/b/صورة.png")
        assertEquals(refs,converter.decode(converter.encode(refs)))
    }
    @Test(expected=IllegalArgumentException::class) fun invalidArrayEntriesAreRejected() { converter.decode("[1]") }
}
