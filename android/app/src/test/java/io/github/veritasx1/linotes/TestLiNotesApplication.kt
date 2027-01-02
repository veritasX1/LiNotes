package io.github.veritasx1.linotes

import android.os.Looper
import org.robolectric.Shadows.shadowOf
import org.robolectric.TestLifecycleApplication
import java.lang.reflect.Method

/**
 * Robolectric takes this one in place of LiNotesApplication because of its name. After every test the main queue runs empty:
 * Robolectric would throw away what still waits there, and Compose, which has asked for a turn and not had it, then waits for
 * it in every later test of the same run („Compose did not get idle“).
 */
class TestLiNotesApplication : LiNotesApplication(), TestLifecycleApplication {
    override fun beforeTest(method: Method) {}
    override fun prepareTest(test: Any) {}
    override fun afterTest(method: Method) = shadowOf(Looper.getMainLooper()).idle()
}
