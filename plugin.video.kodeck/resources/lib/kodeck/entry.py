"""What Kodeck's own keyboard and dropdowns do, without anything of Kodi."""

COLUMNS, ROWS = 12, 4
# The keyboard's keys, row by row: the letters where a language's keyboards have them, and what an address needs
LETTERS = {
    "de": ("1234567890-_", "qwertzuiopü/", "asdfghjklöä:", "yxcvbnmß.@?="),
    "en": ("1234567890-_", "qwertyuiop'/", "asdfghjkl;,:", "zxcvbnm&.@?="),
}
SIGNS = ("[](){}<>+*=%", "&#$§€£!?\"'`^", ".,:;/\\|~@…°·", "-_–„“”«»¿¡×÷")
SMALL, CAPITALS, MORE = range(3)  # what the keys type at the moment
LAYERS = ("abc", "ABC", "[#]")  # what each of these is called on the key that leads to it


def keys(language, layer=SMALL):
    """What the keys type, one after another."""
    typed = "".join(SIGNS if layer == MORE else LETTERS.get(language, LETTERS["en"]))
    if layer == CAPITALS:
        return [key.upper() if len(key.upper()) == 1 else key for key in typed]  # "ß" would become two
    return list(typed)


def dropdown_top(row_top, row_height, height, screen=1080, margin=40):
    """Where a dropdown of `height` opens for a row: under it where there is room, else above it, else as far up as
    the screen allows."""
    below = row_top + row_height
    if below + height <= screen - margin:
        return below
    above = row_top - height
    return max(margin, above)


SPACE, DELETE, CLEAR = " ", "delete", "clear"


def typed(text, key):
    """The text after pressing `key`: a letter, SPACE, DELETE (the last character) or CLEAR (all of it)."""
    if key == DELETE:
        return text[:-1]
    if key == CLEAR:
        return ""
    return text + key
