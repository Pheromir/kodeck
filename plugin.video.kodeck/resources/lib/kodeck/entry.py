"""What Kodeck's own keyboard and dropdowns do, without anything of Kodi."""

# The keyboard's keys, row by row: what an address needs, and a German search's letters
KEY_ROWS = ("1234567890-_", "qwertzuiopü/", "asdfghjklöä:", "yxcvbnmß.@?=")
KEYS = [key for row in KEY_ROWS for key in row]
COLUMNS = len(KEY_ROWS[0])
SHOWN = 54  # characters the field has room for; a longer text shows its end, where one types
CURSOR = "[COLOR FF7C3AED]|[/COLOR]"


def shown(text, room=SHOWN):
    """The field's text: its end where it is longer than the field, and the cursor after it."""
    if len(text) > room:
        text = "…" + text[-(room - 1):]
    return text + CURSOR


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


def button_under(column, buttons, columns=COLUMNS):
    """The button under a column of keys, of `buttons` side by side under them."""
    return min(buttons - 1, column * buttons // columns)


def column_over(button, buttons, columns=COLUMNS):
    """The column of keys over the middle of a button."""
    return min(columns - 1, int((button + 0.5) * columns / buttons))
