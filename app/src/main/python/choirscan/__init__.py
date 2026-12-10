"""Choir Scan: on-device recognition of a highlighted choral excerpt.

Wraps homr (https://github.com/liebharc/homr, AGPL-3.0 with the homr app
permission) and adds the pieces the app needs: a fixed staff layout chosen by
the user, one part per sung voice, lyrics aligned from an OCR pass, and
trimming to the bars the user picks.
"""
