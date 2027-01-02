package io.github.veritasx1.linotes

/**
 * The only way into the system's log (card abe9d2ea): a fixed sentence and the kind of the error, never its message or its trace.
 * Whoever wrote the message may have put an address or a file name from a note into it.
 */
internal fun logged(what: String, error: Throwable? = null) {
    android.util.Log.w("LiNotes", if (error == null) what else "$what: ${error.javaClass.simpleName}")
}
