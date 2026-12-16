"""Kodeck's own settings page: what it lists and how a value reads, without anything of Kodi. The values are Kodi's
add-on settings (resources/settings.xml), which Kodi's own dialog shows too."""

ON, OFF = 30129, 30130


def _toggle(setting_id, label, helps=None, needs=None):
    return {"kind": "toggle", "id": setting_id, "label": label, "help": helps, "needs": needs}


# a group's heading, then its settings. The first group has none: right under the page's title it needs none, and the
# focus would land on it going up from the first setting, Kodi's list moving there before the window moves it back
GROUPS = [
    (None, [
        {"kind": "choice", "id": "language", "label": 30124, "help": 30125,
         "options": [("system", 30126), ("en", 30127), ("de", 30128)]},
    ]),
    (30100, [
        {"kind": "text", "id": "server_url", "label": 30101, "help": 30102},
        _toggle("verify_tls", 30103, 30104),
        {"kind": "action", "id": "link", "label": 30105, "help": 30106},
        {"kind": "action", "id": "unlink", "label": 30107, "help": 30108},
    ]),
    (30110, [
        {"kind": "choice", "id": "page_size", "label": 30109, "help": None,
         "options": [(str(n), None) for n in range(25, 201, 25)]},
        _toggle("classic_view", 30113, 30114),
        _toggle("report_progress", 30111, 30112),
        _toggle("own_player", 30115, 30116),
        _toggle("osd_chat", 30117, 30118, needs="own_player"),
        {"kind": "choice", "id": "chat_emotes", "label": 30135, "help": 30136, "needs": "own_player",
         "options": [("all", 30137), ("platform", 30138), ("off", 30139)]},
        _toggle("chat_emotes_animated", 30140, 30141, needs=("own_player", ("chat_emotes", "off"))),
        _toggle("theater", 30119, 30120, needs="own_player"),
        _toggle("seek_accelerate", 30121, 30122, needs="own_player"),
    ]),
]


def entries():
    return [entry for _, group in GROUPS for entry in group]


def option_text(label, value, t):
    return t(label) if label else value


def value_text(entry, value, t):
    """How a setting's value reads on its row."""
    if entry["kind"] == "toggle":
        return t(ON) if value == "true" else t(OFF)
    if entry["kind"] == "choice":
        for option, label in entry["options"]:
            if option == value:
                return option_text(label, option, t)
        return value
    if entry["kind"] == "text":
        return value
    return ""


def rows(values, t):
    """The page's rows, a group's heading before its settings: {kind, id, label, value, help, on, off}. `off` is a
    setting that has no effect while what it needs isn't so (the chat while Kodi's player plays; see `effective`)."""
    listed = []
    for heading, group in GROUPS:
        if heading:
            listed.append({"kind": "heading", "id": "", "label": t(heading), "value": "", "help": "", "on": False,
                           "off": False})
        for entry in group:
            value = values.get(entry["id"], "")
            listed.append({
                "kind": entry["kind"], "id": entry["id"], "label": t(entry["label"]),
                "value": value_text(entry, value, t), "help": t(entry["help"]) if entry["help"] else "",
                "on": value == "true", "off": not effective(entry.get("needs"), values),
            })
    return listed


def effective(needs, values):
    """Whether a setting has an effect: `needs` is a switch that must be on, or a tuple of conditions, each a switch
    that must be on or a `(setting, value)` it must not have."""
    if not needs:
        return True
    if isinstance(needs, str):
        needs = (needs,)
    return all(values.get(need) == "true" if isinstance(need, str) else values.get(need[0]) != need[1]
               for need in needs)


def switch_picture(row):
    """The picture of a row's switch: on or off, dimmed while it has no effect; none for a row without one."""
    if row["kind"] != "toggle":
        return ""
    return "kodeck-switch-%s%s.png" % ("on" if row["on"] else "off", "-dim" if row["off"] else "")


def toggled(value):
    return "false" if value == "true" else "true"


def step_past_headings(rows_shown, index, step):
    """Where the focus goes when it lands on a heading: on along `step`, or back the other way at an end."""
    position = index
    while 0 <= position < len(rows_shown) and rows_shown[position]["kind"] == "heading":
        position += step
    if not 0 <= position < len(rows_shown):
        position = index
        while 0 <= position < len(rows_shown) and rows_shown[position]["kind"] == "heading":
            position -= step
    return position if 0 <= position < len(rows_shown) else index
