package io.github.veritasx1.linotes

import android.content.pm.ApplicationInfo
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.xmlpull.v1.XmlPullParser

/** Card 72e9c4bc: what LiNotes keeps is neither copied into a cloud nor to another device by Android. Read from the built manifest. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class StaysOnTheDeviceTest {
    private val context = ApplicationProvider.getApplicationContext<android.content.Context>()

    @Test
    fun noBackup() {
        assertEquals("allowBackup", 0, context.applicationInfo.flags and ApplicationInfo.FLAG_ALLOW_BACKUP)
        // both parts of the rules leave out every place an app can write to
        val left = mutableMapOf<String, MutableSet<String>>()
        val rules = context.resources.getXml(R.xml.data_extraction_rules)
        var part = ""
        while (rules.next() != XmlPullParser.END_DOCUMENT) if (rules.eventType == XmlPullParser.START_TAG) when (rules.name) {
            "cloud-backup", "device-transfer" -> { part = rules.name; left[part] = mutableSetOf() }
            "exclude" -> {
                assertTrue("only a part of it", rules.getAttributeValue(null, "path") in listOf(null, "."))
                left.getValue(part) += rules.getAttributeValue(null, "domain")
            }
            "include" -> throw AssertionError("something is copied: $part")
        }
        assertEquals(setOf("cloud-backup", "device-transfer"), left.keys)
        left.forEach { (where, domains) -> assertTrue("$where: $domains", domains.containsAll(listOf("root", "file", "database", "sharedpref"))) }
    }
}
