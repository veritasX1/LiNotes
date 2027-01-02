package io.github.veritasx1.linotes.ui

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Typeface

/** Note boxes (card b51e91a0): paragraphs in a tinted box with a sign – info, tip, warning, question. A box is a run of
 *  paragraphs of one kind; the same names and rules as on Ubuntu, see shared/hinweise/faelle.json. */
object Hints {
    val KINDS = setOf("info", "tip", "warn", "ask")
    /** Apple's accessible blue, green, orange and purple: the sign stands out 3:1 or better on every ground. */
    fun color(kind: String, dark: Boolean): Int = when (kind) {
        "info" -> if (dark) 0xFF409CFF else 0xFF0040DD
        "tip" -> if (dark) 0xFF30DB5B else 0xFF248A3D
        "warn" -> if (dark) 0xFFFFB340 else 0xFFC93400
        else -> if (dark) 0xFFDA8FFF else 0xFF8944AB
    }.toInt()
    /** The ground of the box: light enough for black text, dark enough for white. */
    fun ground(kind: String, dark: Boolean): Int = (color(kind, dark) and 0x00FFFFFF) or ((if (dark) 0x33 else 0x1F) shl 24)

    /** The first paragraph of a box? */
    fun begins(types: List<String>, index: Int) = types[index] in KINDS && (index == 0 || types[index - 1] != types[index])
    /** The last paragraph of the box [index] is in. */
    fun end(types: List<String>, index: Int): Int {
        var last = index
        while (last + 1 < types.size && types[last + 1] == types[index]) last++
        return last
    }

    /** The sign in a circle (warning: a triangle) of radius [r]. */
    fun draw(canvas: Canvas, kind: String, x: Float, y: Float, r: Float, dark: Boolean) {
        val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = color(kind, dark) }
        val sign = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = if (dark) 0xFF000000.toInt() else 0xFFFFFFFF.toInt(); strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND; strokeWidth = r * 0.2f
        }
        if (kind == "warn") canvas.drawPath(Path().apply { moveTo(x, y - r); lineTo(x + r * 1.08f, y + r * 0.88f); lineTo(x - r * 1.08f, y + r * 0.88f); close() },
            Paint(fill).apply { style = Paint.Style.FILL_AND_STROKE; strokeWidth = r * 0.25f; strokeJoin = Paint.Join.ROUND })
        else canvas.drawCircle(x, y, r, fill)
        when (kind) {
            "info" -> { canvas.drawCircle(x, y - r * 0.45f, r * 0.13f, sign); canvas.drawLine(x, y - r * 0.08f, x, y + r * 0.5f, sign) }
            "warn" -> { canvas.drawLine(x, y - r * 0.35f, x, y + r * 0.2f, sign); canvas.drawCircle(x, y + r * 0.55f, r * 0.12f, sign) }
            "tip" -> {       // a light bulb
                canvas.drawCircle(x, y - r * 0.17f, r * 0.4f, sign)
                for (line in listOf(0.38f, 0.58f)) canvas.drawLine(x - r * 0.15f, y + r * line, x + r * 0.15f, y + r * line, Paint(sign).apply { strokeWidth = r * 0.13f })
            }
            else -> canvas.drawText("?", x, y + r * 0.5f, Paint(sign).apply { textSize = r * 1.45f; textAlign = Paint.Align.CENTER; typeface = Typeface.DEFAULT_BOLD })
        }
    }
}
