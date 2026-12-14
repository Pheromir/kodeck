"""Kodeck's texts read from its strings.po files, for a language of its own choosing rather than Kodi's."""

import re

ENTRY = re.compile(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"\s*\nmsgstr "((?:[^"\\]|\\.)*)"')
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def unescape(text):
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), m.group(1)), text)


def parse(text):
    """{id: text}: the translation, or the English source where a string has none."""
    return {int(i): unescape(translated or source) for i, source, translated in ENTRY.findall(text)}


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())
