package com.cryptok.choirscanner.player

import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Document
import org.w3c.dom.Element
import java.io.StringReader
import java.io.StringWriter
import javax.xml.parsers.DocumentBuilderFactory
import javax.xml.transform.OutputKeys
import javax.xml.transform.TransformerFactory
import javax.xml.transform.dom.DOMSource
import javax.xml.transform.stream.StreamResult

/**
 * "Check bars": instead of editing notes, the user picks the right reading of each bar the reader was
 * unsure of, from a few candidates drawn as music, or says none of them is right.
 *
 * The candidates come from candidates.json (choirscan/candidates.py), written next to full.musicxml:
 * per unsure bar of a part, up to 3 readings as whole MusicXML <measure> elements, reading 0 being what
 * the reader wrote. Bars count from the start of the whole reading (as positions.json), so the section's
 * startBar shifts them onto practice.musicxml.
 *
 * What the user decided is kept in checks.json: {"bars": [{"part", "measure", "pick"}]}, pick being the
 * reading chosen or [NONE] for "none of these".
 */
object BarChoices {
    const val NONE = -1

    data class Reading(val score: Double, val label: String, val xml: String)

    /** [view], when the reader found the staff on the page: the part of crop.png to show,
     *  barline to barline with the lyrics under it (choirscan/snippet.py). */
    data class Box(
        val system: Int, val x0: Float, val x1: Float, val y0: Float, val y1: Float,
        val view: View? = null,
    )

    data class View(val x0: Float, val y0: Float, val x1: Float, val y1: Float)

    /** [measure] is 0-based in full.musicxml. */
    data class Bar(val part: String, val measure: Int, val conf: Double, val box: Box?, val readings: List<Reading>) {
        val key get() = "$part:$measure"
    }

    /** The unsure bars inside the section (bars [startBar, startBar + barCount)), in score order. */
    fun parse(candidatesJson: String, startBar: Int, barCount: Int, partOrder: List<String>): List<Bar> {
        val bars = JSONObject(candidatesJson).optJSONArray("bars") ?: return emptyList()
        val out = ArrayList<Bar>()
        for (i in 0 until bars.length()) {
            val b = bars.getJSONObject(i)
            val measure = b.getInt("measure")
            if (measure < startBar || measure >= startBar + barCount) continue
            val rs = b.optJSONArray("readings") ?: continue
            val readings = (0 until rs.length()).map { k ->
                val r = rs.getJSONObject(k)
                Reading(r.optDouble("score", 0.0), r.optString("label", ""), r.getString("xml"))
            }
            if (readings.isEmpty()) continue
            val box = b.optJSONObject("box")?.let {
                Box(
                    it.optInt("system"), it.optDouble("x0").toFloat(), it.optDouble("x1").toFloat(),
                    it.optDouble("y0").toFloat(), it.optDouble("y1").toFloat(),
                    it.optJSONObject("view")?.let { v ->
                        View(
                            v.optDouble("x0").toFloat(), v.optDouble("y0").toFloat(),
                            v.optDouble("x1").toFloat(), v.optDouble("y1").toFloat(),
                        )
                    },
                )
            }
            out.add(Bar(b.getString("part"), measure, b.optDouble("conf", 0.0), box, readings))
        }
        val order = partOrder.withIndex().associate { it.value to it.index }
        return out.sortedWith(compareBy({ it.measure }, { order[it.part] ?: Int.MAX_VALUE }))
    }

    // ------------------------------------------------------------------ decisions (checks.json)

    fun readChecks(json: String?): Map<String, Int> {
        if (json.isNullOrBlank()) return emptyMap()
        val bars = runCatching { JSONObject(json).getJSONArray("bars") }.getOrNull() ?: return emptyMap()
        return (0 until bars.length()).associate { i ->
            val b = bars.getJSONObject(i)
            "${b.getString("part")}:${b.getInt("measure")}" to b.getInt("pick")
        }
    }

    fun writeChecks(checks: Map<String, Int>): String = JSONObject().put(
        "bars",
        JSONArray(
            checks.map { (key, pick) ->
                val part = key.substringBeforeLast(':')
                val measure = key.substringAfterLast(':').toInt()
                JSONObject().put("part", part).put("measure", measure).put("pick", pick)
            },
        ),
    ).toString(1)

    // ------------------------------------------------------------------ drawing one reading

    /**
     * A one-bar MusicXML score of [bar]'s part with [reading]'s notes, for engraving and playing: the
     * part's clef, key, time and divisions in force at that bar, then the reading's notes and lyrics.
     */
    fun miniScore(practiceXml: String, startBar: Int, bar: Bar, reading: Int): String {
        val doc = parse(practiceXml)
        val part = doc.documentElement.children("part").firstOrNull { it.getAttribute("id") == bar.part }
            ?: error("No part ${bar.part}")
        val index = bar.measure - startBar
        val measures = part.children("measure")
        require(index in measures.indices) { "Bar ${bar.measure + 1} is outside the section" }
        // Attributes in force: the latest of each kind up to and including this bar
        val state = LinkedHashMap<String, Element>()
        for (m in measures.subList(0, index + 1)) {
            for (a in m.children("attributes")) for (c in a.children()) state[c.tagName] = c
        }
        val name = doc.documentElement.children("part-list").firstOrNull()
            ?.children("score-part")?.firstOrNull { it.getAttribute("id") == bar.part }
            ?.children("part-name")?.firstOrNull()?.textContent ?: ""
        val readingEl = parseMeasure(bar.readings[reading].xml)

        val out = newDocument()
        val root = out.createElement("score-partwise").also { it.setAttribute("version", "4.0"); out.appendChild(it) }
        val list = out.createElement("part-list").also { root.appendChild(it) }
        list.appendChild(out.createElement("score-part").apply {
            setAttribute("id", "P1")
            appendChild(out.createElement("part-name").apply { textContent = name })
        })
        val p = out.createElement("part").also { it.setAttribute("id", "P1"); root.appendChild(it) }
        val m = out.createElement("measure").also { it.setAttribute("number", "1"); p.appendChild(it) }
        val attrs = out.createElement("attributes").also { m.appendChild(it) }
        // The reading's own attributes (it may change key or time here) win over the ones carried in
        for (a in readingEl.children("attributes")) for (c in a.children()) state[c.tagName] = c
        for (tag in ATTR_ORDER) state[tag]?.let { attrs.appendChild(out.importNode(it, true)) }
        for (c in readingEl.children()) {
            if (c.tagName == "note" || c.tagName == "backup" || c.tagName == "forward") {
                m.appendChild(out.importNode(c, true))
            }
        }
        return serialize(out)
    }

    // ------------------------------------------------------------------ choosing a reading

    /**
     * practice.musicxml with [bar]'s notes replaced by [reading]'s. Notes go into the places of the old ones,
     * so directions between them (tempo words) stay where they were.
     */
    fun apply(practiceXml: String, startBar: Int, bar: Bar, reading: Int): String {
        val doc = parse(practiceXml)
        val part = doc.documentElement.children("part").firstOrNull { it.getAttribute("id") == bar.part }
            ?: error("No part ${bar.part}")
        val m = part.children("measure").getOrNull(bar.measure - startBar) ?: error("Bar ${bar.measure + 1} is outside the section")
        val fresh = parseMeasure(bar.readings[reading].xml).children().filter { it.tagName in TIMED }
        val old = m.children().filter { it.tagName in TIMED }
        var last: Element? = null
        for ((i, el) in old.withIndex()) {
            if (i < fresh.size) {
                val n = doc.importNode(fresh[i], true)
                m.replaceChild(n, el)
                last = n as Element
            } else {
                m.removeChild(el)
            }
        }
        for (el in fresh.drop(old.size)) {
            val n = doc.importNode(el, true)
            val after = last?.nextSibling
            if (after != null) m.insertBefore(n, after) else m.appendChild(n)
            last = n as Element
        }
        return serialize(doc)
    }

    /**
     * positions.json after a reading was chosen for [bar]: that bar's placed notes move to the new
     * onsets (one by one, in order) and count as checked (conf 1), so the player stops flagging them.
     */
    fun positionsAfter(positionsJson: String, practiceXml: String, startBar: Int, bar: Bar): String {
        val o = JSONObject(positionsJson)
        val notes = o.optJSONObject("notes") ?: return positionsJson
        val list = notes.optJSONArray(bar.part) ?: return positionsJson
        val onsets = soundingOnsets(practiceXml, bar.part, bar.measure - startBar)
        val here = (0 until list.length()).map { list.getJSONObject(it) }.filter { it.getInt("measure") == bar.measure }
            .sortedBy { it.getDouble("onset") }
        for ((i, n) in here.withIndex()) {
            onsets.getOrNull(i)?.let { n.put("onset", it) }
            n.put("conf", 1.0)
        }
        return o.toString()
    }

    /** Onsets (quarters from the bar start) of the sounding notes of one bar of a part, as positions.py counts them. */
    fun soundingOnsets(practiceXml: String, partId: String, index: Int): List<Double> {
        val doc = parse(practiceXml)
        val part = doc.documentElement.children("part").firstOrNull { it.getAttribute("id") == partId } ?: return emptyList()
        var divisions = 1.0
        val measures = part.children("measure")
        for ((i, m) in measures.withIndex()) {
            for (a in m.children("attributes")) a.children("divisions").firstOrNull()?.textContent?.trim()?.toDoubleOrNull()?.let { divisions = it }
            if (i != index) continue
            var t = 0.0
            val seen = sortedSetOf<Double>()
            for (el in m.children()) {
                val d = el.children("duration").firstOrNull()?.textContent?.trim()?.toDoubleOrNull() ?: 0.0
                when (el.tagName) {
                    "backup" -> t -= d
                    "forward" -> t += d
                    "note" -> {
                        if (el.children("chord").isNotEmpty() || el.children("grace").isNotEmpty() || el.children("cue").isNotEmpty()) continue
                        if (el.children("rest").isEmpty()) seen.add(t)
                        t += d
                    }
                }
            }
            return seen.map { it / divisions }
        }
        return emptyList()
    }

    // ------------------------------------------------------------------ XML helpers

    private val TIMED = setOf("note", "backup", "forward")
    private val ATTR_ORDER = listOf(
        "footnote", "level", "divisions", "key", "time", "staves", "part-symbol", "instruments", "clef",
        "staff-details", "transpose", "directive", "measure-style",
    )

    private fun factory() = DocumentBuilderFactory.newInstance().apply {
        isNamespaceAware = false
        isValidating = false
        runCatching { setFeature("http://apache.org/xml/features/nonvalidating/load-external-dtd", false) }
    }

    private fun parse(xml: String): Document = factory().newDocumentBuilder().apply {
        setEntityResolver { _, _ -> org.xml.sax.InputSource(StringReader("")) }
    }.parse(org.xml.sax.InputSource(StringReader(xml)))

    private fun parseMeasure(xml: String): Element = parse(xml).documentElement

    private fun newDocument(): Document = factory().newDocumentBuilder().newDocument()

    private fun serialize(doc: Document): String {
        val t = TransformerFactory.newInstance().newTransformer()
        t.setOutputProperty(OutputKeys.ENCODING, "UTF-8")
        val w = StringWriter()
        t.transform(DOMSource(doc), StreamResult(w))
        return w.toString()
    }

    private fun Element.children(name: String? = null): List<Element> {
        val out = ArrayList<Element>()
        var n = firstChild
        while (n != null) {
            if (n is Element && (name == null || n.tagName == name)) out.add(n)
            n = n.nextSibling
        }
        return out
    }
}
