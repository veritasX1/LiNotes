package io.github.veritasx1.linotes

import org.junit.rules.ExternalResource
import org.junit.rules.TemporaryFolder
import java.io.File

/** The files both apps share (shared/interop): what the other one wrote, for this one to open. */
object Interop {
    private val repo = File(System.getProperty("linotes.repo") ?: error("linotes.repo fehlt (app/build.gradle.kts)"))
    val server = File(repo, "server")
    fun read(name: String) = File(repo, "shared/interop/$name").readText()
    /** What Android writes. Kept in build/, and in the repository only with -Pinterop: fresh keys on every run would change it each time. */
    fun write(name: String, text: String) {
        val folder = if (System.getProperty("linotes.interop") != null) File(repo, "shared/interop") else File(repo, "android/app/build/interop")
        folder.mkdirs(); File(folder, name).writeText(text + "\n")
    }
}

/** The real server of this repository, on a free port and in an empty folder. Needs python3 with flask (server/requirements.txt). */
class TestServer : ExternalResource() {
    private val folder = TemporaryFolder()
    private var process: Process? = null
    lateinit var url: String private set
    lateinit var invites: List<String> private set

    private lateinit var data: File

    override fun before() {
        folder.create()
        data = folder.newFolder("daten")
        start(0)
    }

    private fun python(script: String, vararg args: String) {
        val done = ProcessBuilder("python3", "-c", script, *args).redirectErrorStream(true).start()
        val said = done.inputStream.bufferedReader().readText()
        check(done.waitFor() == 0) { said }
    }

    /** As backup.sh does it. */
    fun backup(name: String = "sicherung") = python("""
import os, shutil, sqlite3, sys
shutil.copytree(sys.argv[1] + "/files", sys.argv[2] + "/files")
sqlite3.connect(sys.argv[1] + "/linotes.db").backup(sqlite3.connect(sys.argv[2] + "/linotes.db"))
""".trim(), data.path, File(folder.root, name).path)

    /** Puts the backup back and starts the service again, under the same address. */
    fun restore(name: String = "sicherung") {
        stop()
        data.deleteRecursively()
        File(folder.root, name).copyRecursively(data)
        start(url.substringAfterLast(":").toInt())
    }

    private fun start(port: Int) {
        val log = File(folder.root, "server.log")
        val script = """
import sys, threading
from linotes_server.app import create_app
from werkzeug.serving import make_server
app = create_app(sys.argv[1])
server = make_server("127.0.0.1", int(sys.argv[2]), app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
print(server.server_port, *(app.store.create_invite() for _ in range(5)), flush=True)
sys.stdin.read()
""".trim()
        val started = ProcessBuilder("python3", "-c", script, data.path, "$port").directory(Interop.server)
            .redirectError(ProcessBuilder.Redirect.to(log)).start()
        process = started
        val line = started.inputStream.bufferedReader().readLine() ?: run { started.waitFor(); after(log.readText()) }
        val (used, codes) = line.split(" ").let { it.first() to it.drop(1) }
        url = "http://127.0.0.1:$used"; invites = codes
    }

    private fun after(log: String): Nothing { folder.delete(); error("Testserver startet nicht: ${log.takeLast(600)}") }

    override fun after() {
        stop()
        folder.delete()
    }

    private fun stop() {
        process?.run { outputStream.close(); if (!waitFor(5, java.util.concurrent.TimeUnit.SECONDS)) destroyForcibly().waitFor() }
    }
}
