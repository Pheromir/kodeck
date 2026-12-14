"""Kodeck's own settings page: what it lists and how a value reads, without anything of Kodi. The values are Kodi's
add-on settings (resources/settings.xml), which Kodi's own dialog shows too."""

ON, OFF = 30129, 30130


def _toggle(setting_id, label, helps=None, needs=None):
    return {"kind": "toggle", "id": setting_id, "label": label, "help": helps, "needs": needs}


GROUPS = [
    (30123, [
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
    setting that has no effect while the one it needs is off (the chat while Kodi's player plays)."""
    listed = []
    for heading, group in GROUPS:
        listed.append({"kind": "heading", "id": "", "label": t(heading), "value": "", "help": "", "on": False,
                       "off": False})
        for entry in group:
            value = values.get(entry["id"], "")
            listed.append({
                "kind": entry["kind"], "id": entry["id"], "label": t(entry["label"]),
                "value": value_text(entry, value, t), "help": t(entry["help"]) if entry["help"] else "",
                "on": value == "true", "off": bool(entry.get("needs")) and values.get(entry["needs"]) != "true",
            })
    return listed


def switch_picture(row):
    """The picture of a row's switch: on or off, dimmed while it has no effect; none for a row without one."""
    if row["kind"] != "toggle":
        return ""
    return "kodeck-switch-%s%s.png" % ("on" if row["on"] else "off", "-dim" if row["off"] else "")


SWITCHES = ("kodeck-switch-on.png", "kodeck-switch-off.png", "kodeck-switch-on-dim.png", "kodeck-switch-off-dim.png")


def switch_number(row):
    """The number of a row's switch picture in SWITCHES, from 1, for the window's copy of the focused row; "" for
    none (see make_skin.focused_value_and_switch)."""
    picture = switch_picture(row) if row else ""
    return str(SWITCHES.index(picture) + 1) if picture else ""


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
