package com.cryptok.choirscanner.data

import com.cryptok.choirscanner.ml.PagePiece
import com.cryptok.choirscanner.ml.Placement
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * What a section was read from, kept in its folder so its staff labels can be fixed and the
 * music read again later without highlighting it again: the staff map (staffmap.json), the
 * words found on crop.png (words.json) and, for a section joined from several pages, the
 * pages (page1.png, ...) and where each went in crop.png (pages.json).
 */
object SavedReading {
    private const val MAP = "staffmap.json"
    private const val WORDS = "words.json"
    private const val PAGES = "pages.json"
    private const val GUESS = "staffmap.guess.json"

    /**
     * Saves what the section was read from. [guess] is the map as first guessed: written once, so
     * after later fixes it still holds what the app got wrong.
     */
    fun save(dir: File, map: StaffMap?, words: String?, pages: List<PagePiece>?, guess: StaffMap? = null) {
        map?.let { File(dir, MAP).writeText(mapJson(it).toString()) }
        val g = File(dir, GUESS)
        if (guess != null && !g.exists()) g.writeText(mapJson(guess).toString())
        words?.let { File(dir, WORDS).writeText(it) }
        val f = File(dir, PAGES)
        if (pages.isNullOrEmpty()) f.delete() else f.writeText(pagesJson(pages).toString())
    }

    fun map(dir: File): StaffMap? = read(dir, MAP) { parseMap(JSONObject(it)) }

    /** The staff map the app first guessed, if kept (sections read before this was added have none). */
    fun guess(dir: File): StaffMap? = read(dir, GUESS) { parseMap(JSONObject(it)) }

    fun words(dir: File): String? = read(dir, WORDS) { JSONArray(it); it }

    /** The pages of a joined section, or null when there is one crop or a page file is gone. */
    fun pages(dir: File): List<PagePiece>? = read(dir, PAGES) { text ->
        val a = JSONArray(text)
        val list = (0 until a.length()).map { i ->
            val o = a.getJSONObject(i)
            PagePiece(File(dir, o.getString("file")), Placement(o.getInt("left"), o.getInt("top"), o.getDouble("scale").toFloat()))
        }
        list.takeIf { l -> l.isNotEmpty() && l.all { it.file.exists() } }
    }

    fun mapJson(map: StaffMap): JSONObject = JSONObject()
        .put(
            "systems",
            JSONArray(
                map.systems.map { row ->
                    JSONArray(
                        row.map {
                            JSONObject().put("top", it.top.toDouble()).put("bottom", it.bottom.toDouble())
                                .put("left", it.left.toDouble()).put("right", it.right.toDouble()).put("lines", it.lines)
                        },
                    )
                },
            ),
        )
        .put("labels", JSONArray(map.labels.map { row -> JSONArray(row.map { JSONArray(it) }) }))

    fun parseMap(o: JSONObject): StaffMap {
        val sys = o.getJSONArray("systems")
        val systems = (0 until sys.length()).map { i ->
            val row = sys.getJSONArray(i)
            (0 until row.length()).map { j ->
                val b = row.getJSONObject(j)
                StaffRect(
                    b.getDouble("top").toFloat(), b.getDouble("bottom").toFloat(),
                    b.getDouble("left").toFloat(), b.getDouble("right").toFloat(), b.getInt("lines"),
                )
            }
        }
        val lab = o.getJSONArray("labels")
        val labels = (0 until lab.length()).map { i ->
            val row = lab.getJSONArray(i)
            (0 until row.length()).map { j ->
                val codes = row.getJSONArray(j)
                (0 until codes.length()).map { codes.getString(it) }
            }
        }
        return StaffMap(systems, labels)
    }

    private fun pagesJson(pages: List<PagePiece>) = JSONArray(
        pages.map {
            JSONObject().put("file", it.file.name).put("left", it.at.left).put("top", it.at.top).put("scale", it.at.scale.toDouble())
        },
    )

    private fun <T> read(dir: File, name: String, parse: (String) -> T?): T? {
        val f = File(dir, name)
        if (!f.exists()) return null
        return try {
            parse(f.readText())
        } catch (e: Exception) {
            null
        }
    }
}
