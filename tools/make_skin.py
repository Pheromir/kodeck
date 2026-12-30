"""Writes the XML of Kodeck's windows and dialogs (resources/skins/default/1080i) from the sizes in kodeck/layout.py.

Run after changing either; the XML files are committed as written here.
"""

import sys
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin.video.kodeck"
sys.path.insert(0, str(PLUGIN / "resources" / "lib"))
from kodeck import entry, items  # noqa: E402
from kodeck import layout as L  # noqa: E402

BACKGROUND = "FF111215"
SIDEBAR_COLOR = "FF18191D"
PLACEHOLDER = "FF24252B"
TEXT = "FFFFFFFF"
MUTED = "FF9A9CA3"
ACCENT = "FF7C3AED"
LIVE = "FFE5484D"
WARN = "FFFCD34D"  # Tapedeck's warn colours (dark): its state badges
WARN_SOFT = "FF2A2009"
PLATE = "D0000000"  # behind a tile's length and its service's mark
LINK_TEXT = "FFB4B6BC"
PAGE = "Window.Property(kodeck.page)"
LISTED = "String.IsEmpty(Window.Property(kodeck.empty))"  # a page's message has it to itself
REDRAWN = "<visible>String.IsEmpty(Window.Property(kodeck.redraw))</visible>"  # a clear cover, hidden for a frame


def s(string_id):
    # Kodeck's chosen language, which kodi.texts puts on the home window; $ADDON[…] would be Kodi's
    return "$INFO[Window(Home).Property(kodeck.t%d)]" % string_id


def image(left, top, width, height, texture, color=None, extra=""):
    diffuse = ' colordiffuse="%s"' % color if color else ""
    return ('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<texture%s>%s</texture>%s</control>' % (left, top, width, height, diffuse, escape(texture), extra))


def label(left, top, width, height, text, font, color=TEXT, extra="", control_id=None):
    ident = ' id="%d"' % control_id if control_id else ""
    return ('<control type="label"%s><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<font>%s</font><textcolor>%s</textcolor><label>%s</label>%s</control>'
            % (ident, left, top, width, height, font, color, escape(text), extra))


def visible(condition):
    return "<visible>%s</visible>" % escape(condition)


def slides(name, *steps):
    """Moves a control by what a window property has in it (see layout.spot): `steps` are (part, right, down)."""
    return "".join('<animation effect="slide" end="%d,%d" time="0" condition="String.Contains(Window.Property(%s),%s)">'
                   'Conditional</animation>' % (right, down, name, part) for part, right, down in steps)


def at(name, x=True, y=True):
    """Puts a control where a window property says (layout.spot), from the left, the top or both."""
    return slides(name, *[("x%x" % bit, 1 << bit, 0) for bit in range(L.SPOT_BITS) if x],
                  *[("y%x" % bit, 0, 1 << bit) for bit in range(L.SPOT_BITS) if y])


def title_labels(left, top, width, extra, focused, container):
    """A tile's title; on a list's selected tile it scrolls, but only while that list has focus."""
    if not focused:
        return [label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT, extra)]
    has_focus = "Control.HasFocus(%d)" % container
    return [label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT,
                  extra + "<scroll>true</scroll>" + visible(has_focus)),
            label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT, extra + visible("!" + has_focus))]


def state_badges(left, top, max_width, text, size):
    """The state badge (Reconnecting · 4:12, Private show …) in Tapedeck's warn colours, one per width in
    items.STATE_WIDTHS: `text` is the infolabel with its text, `size` the one with the index of its width."""
    parts = []
    for index, width in enumerate(items.STATE_WIDTHS):
        width = min(width, max_width)
        shown = visible("String.IsEqual(%s,%d)" % (size, index))
        parts.append('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>34</height>'
                     '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
                     % (left, top, width, WARN_SOFT, shown))
        parts.append(label(left, top, width, 34, "$INFO[%s]" % text, "font_flag", WARN,
                           "<align>center</align><aligny>center</aligny>" + shown))
    return parts


def service_mark(left, top, size, picture, plate=PLATE, when=""):
    """A service's mark on its round plate: `picture` is the infolabel with its file (kodeck/marks.py)."""
    shown, drawn = visible("!String.IsEmpty(%s)%s" % (picture, when)), int(round(size * L.MARK_DRAWN))
    inset = (size - drawn) // 2
    return [image(left, top, size, size, "kodeck-dot.png", plate, shown),
            image(left + inset, top + inset, drawn, drawn, "$INFO[%s]" % picture, None, shown)]


def channel_picture(left, top):
    """A channel's picture beside its name, its service's mark at its edge; without one the mark in its place."""
    picture, mark = "Window.Property(kodeck.avatar)", "Window.Property(kodeck.mark)"
    size, edge = L.AVATAR, L.on_edge(L.AVATAR, L.AVATAR_MARK)
    return "\n".join([
        '<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height><aspectratio>scale</aspectratio>'
        '<texture diffuse="kodeck-mask-channel.png" background="true">$INFO[%s]</texture></control>' % (left, top, size, size, picture),
        *service_mark(left + edge, top + edge, L.AVATAR_MARK, mark, BACKGROUND, " + !String.IsEmpty(%s)" % picture),
        *service_mark(left, top, size, mark, PLACEHOLDER, " + String.IsEmpty(%s)" % picture)])


def ringed(container):
    """Whether a list's selected item has the focus ring. A list's layout asks about the window in front: behind a menu
    or box, no list of Kodeck's window has focus and the window no properties. The one that had it keeps its ring, as the
    window notes it on Kodi's home window (gui.focused_tile)."""
    return ("[Control.HasFocus(%d) | [System.HasVisibleModalDialog + String.IsEqual(Window(Home).Property(kodeck.focus),%d)]]"
            % (container, container))


def tile(width, height, name, focused, container):
    """One recording's tile: its picture with rounded corners, badges, how far it was watched, and two lines."""
    parts = [
        image(0, 0, width, height, "kodeck-white.png", PLACEHOLDER, "").replace("<texture", '<texture diffuse="kodeck-mask-%s.png"' % name),
        '<control type="image"><left>0</left><top>0</top><width>%d</width><height>%d</height><aspectratio>scale</aspectratio>'
        '<texture diffuse="kodeck-mask-%s.png" background="true">$INFO[ListItem.Art(thumb)]</texture></control>' % (width, height, name),
        '<control type="image"><left>14</left><top>14</top><width>86</width><height>34</height>'
        '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>' % (LIVE, visible("String.IsEqual(ListItem.Property(live),true)")),
        label(14, 14, 86, 34, s(30400), "font_flag", TEXT, "<align>center</align><aligny>center</aligny>"
              + visible("String.IsEqual(ListItem.Property(live),true)")),
        *state_badges(L.BADGE_INSET, L.BADGE_INSET, L.badge_room(width), "ListItem.Property(state)",
                      "ListItem.Property(statesize)"),
        *service_mark(width - L.BADGE_INSET - L.MARK, L.BADGE_INSET, L.MARK, "ListItem.Property(mark)"),
        '<control type="image"><left>%d</left><top>%d</top><width>118</width><height>34</height>'
        '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
        % (width - 132, height - 48, PLATE, visible("!String.IsEmpty(ListItem.Property(length))")),
        label(width - 132, height - 48, 118, 34, "$INFO[ListItem.Property(length)]", "font_flag", TEXT,
              "<align>center</align><aligny>center</aligny>"),
        '<control type="progress"><left>16</left><top>%d</top><width>%d</width><height>6</height>'
        '<texturebg colordiffuse="66FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%s">kodeck-white.png</midtexture>'
        '<info>ListItem.PercentPlayed</info>%s</control>'
        % (height - 14, width - 32, ACCENT, visible("Integer.IsGreater(ListItem.PercentPlayed,0)")),
    ]
    if focused:
        parts.append('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
                     '<texture colordiffuse="%s">kodeck-focus-%s.png</texture>%s</control>'
                     % (-L.RING, -L.RING, width + 2 * L.RING, height + 2 * L.RING, ACCENT, name,
                        visible(ringed(container))))
    parts += title_labels(0, height + 10, width, "", focused, container)
    parts.append(label(0, height + 44, width, 30, "$INFO[ListItem.Label2]", "font10", MUTED))
    # drawn the ring's width in from the item's edges, so the list doesn't cut the ring off at its left and top
    return '<control type="group"><left>%d</left><top>%d</top>\n%s\n</control>' % (L.RING, L.RING, "\n".join(parts))


def recordings(control_id, kind, left, top, width, height, item, tile_size, name, extra):
    layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>'
                       % (tag, item[0], item[1], tile(tile_size[0], tile_size[1], name, focused, control_id), tag))
    # the list starts the ring's width further out, where the tiles' items begin (see tile)
    return ('<control type="%s" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<onleft>%d</onleft><scrolltime tween="cubic" easing="out">220</scrolltime>%s\n%s\n</control>'
            % (kind, control_id, left - L.RING, top - L.RING, width + L.RING, height + 2 * L.RING, L.SIDEBAR_LIST,
               extra, "\n".join(layouts)))


def home():
    rows = []
    width = 1920 - L.CONTENT_X
    for group, header, row in zip(L.ROW_GROUPS, L.ROW_HEADERS, L.ROW_LISTS):
        # the window says where each group is (rows without entries are left out)
        rows.append(
            '<control type="group" id="%d"><left>%d</left><top>0</top>%s\n%s\n%s\n</control>' % (
                group, L.CONTENT_X,
                visible("String.IsEqual(%s,home) + Integer.IsGreater(Container(%d).NumItems,0) + %s" % (PAGE, row, LISTED))
                + at("kodeck.at.%d" % group, x=False),
                label(0, 0, width - 60, L.ROW_HEADER, "", "font30_title", TEXT, control_id=header),
                recordings(row, "list", 0, L.ROW_HEADER, width, L.ROW_TILE[1] + L.ROW_TEXT,
                           (L.ROW_ITEM_WIDTH, L.ROW_TILE[1] + L.ROW_TEXT), L.ROW_TILE, "row",
                           "<orientation>horizontal</orientation>")))
    return "\n".join(rows)


def grid_pages():
    width = 1920 - L.CONTENT_X
    grid_visible = "!String.IsEqual(%s,home) + !String.IsEqual(%s,channels) + !String.IsEqual(%s,settings) + %s" % (
        PAGE, PAGE, PAGE, LISTED)
    return "\n".join([
        label(L.CONTENT_X, 44, width - 60, 64, "$INFO[Window.Property(kodeck.title)]", "font45_title", TEXT,
              visible("!String.IsEqual(%s,home)" % PAGE), L.TITLE),
        recordings(L.GRID, "panel", L.CONTENT_X, L.GRID_TOP, width, 1080 - L.GRID_TOP, L.GRID_ITEM, L.GRID_TILE, "grid",
                   "<orientation>vertical</orientation>" + visible(grid_visible)),
        channels(),
        settings_page(),
        message(L.CONTENT_X, width - 160, False, L.EMPTY),
    ])


def message(left, width, beside, control_id=None):
    """What the page says in place of a list: that there is nothing, why it couldn't be loaded. `beside` the open sidebar
    it is drawn over the shade that is over the page then."""
    return label(left, 420, width, 120, "$INFO[Window.Property(kodeck.empty)]", "font13", MUTED,
                 "<align>center</align><wrapmultiline>true</wrapmultiline>"
                 + visible("!String.IsEmpty(Window.Property(kodeck.empty)) + %sControl.HasFocus(%d)"
                           % ("" if beside else "!", L.SIDEBAR_LIST)), control_id)


def channels():
    size = L.CHANNEL_PICTURE
    left = (L.CHANNEL_ITEM[0] - size) // 2
    layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        parts = [
            image(left, 10, size, size, "kodeck-white.png", PLACEHOLDER).replace("<texture", '<texture diffuse="kodeck-mask-channel.png"'),
            '<control type="image"><left>%d</left><top>10</top><width>%d</width><height>%d</height><aspectratio>scale'
            '</aspectratio><texture diffuse="kodeck-mask-channel.png" background="true">$INFO[ListItem.Art(thumb)]</texture>'
            '</control>' % (left, size, size),
            image(left + (size - 80) // 2, 10 + (size - 80) // 2, 80, 80, "kodeck-icon-channels.png", MUTED,
                  visible("String.IsEmpty(ListItem.Art(thumb))")),
            *title_labels(0, size + 24, L.CHANNEL_ITEM[0], "<align>center</align>", focused, L.CHANNELS),
            label(0, size + 58, L.CHANNEL_ITEM[0], 30, "$INFO[ListItem.Label2]", "font10", MUTED, "<align>center</align>"),
        ]
        if focused:
            parts.append('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
                         '<texture colordiffuse="%s">kodeck-focus-channel.png</texture>%s</control>'
                         % (left - L.RING, 10 - L.RING, size + 2 * L.RING, size + 2 * L.RING, ACCENT,
                            visible(ringed(L.CHANNELS))))
        edge = L.on_edge(size, L.CHANNEL_MARK)
        parts += service_mark(left + edge, 10 + edge, L.CHANNEL_MARK, "ListItem.Property(mark)", BACKGROUND)
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>' % (tag, L.CHANNEL_ITEM[0], L.CHANNEL_ITEM[1],
                                                               "\n".join(parts), tag))
    return ('<control type="panel" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<onleft>%d</onleft><orientation>vertical</orientation><scrolltime tween="cubic" easing="out">220</scrolltime>'
            '%s\n%s\n</control>' % (L.CHANNELS, L.CONTENT_X, L.GRID_TOP, 1920 - L.CONTENT_X, 1080 - L.GRID_TOP,
                                    L.SIDEBAR_LIST, visible("String.IsEqual(%s,channels) + %s" % (PAGE, LISTED)), "\n".join(layouts)))


def settings_page():
    """Kodeck's own settings (see kodeck/settings_page.py): a group's heading, then a row per setting with its
    value or a switch; the focused row's help stands beside the list. A row's properties heading and toggle are
    "true" or empty, set once: a list's layout neither takes String.IsEqual of a property against a word nor
    evaluates a visibility again when the property changes. Over the list lies a clear cover (SETTINGS_REDRAW),
    which the window hides for a frame after a change, so that Kodi draws the rows again. Up and down at the list's
    ends lead to the cover, which takes no focus: the list neither wraps round nor moves."""
    w, h = L.SETTINGS_ROW
    heading = "!String.IsEmpty(ListItem.Property(heading))"
    toggle = "!String.IsEmpty(ListItem.Property(toggle))"

    def row(focused):
        parts = []
        if focused:
            parts.append('<control type="image"><left>0</left><top>6</top><width>%d</width><height>%d</height>'
                         '<texture border="20" colordiffuse="FF2A2B31">kodeck-pill.png</texture>%s</control>'
                         % (w, h - 12, visible("%s + !%s" % (ringed(L.SETTINGS), heading))))
        # a dimmed row (off) comes with its colour in its text
        parts += [
            label(24, 26, w - 48, 60, "$INFO[ListItem.Label]", "font25_title", MUTED, visible(heading)),
            label(28, 0, w - 520, h, "$INFO[ListItem.Label]", "font13", TEXT,
                  "<aligny>center</aligny>" + visible("!" + heading)),
        ]
        parts += value_and_switch("ListItem.Label2", "ListItem.Property(switch)", "!%s + !%s" % (heading, toggle))
        return "\n".join(parts)

    shown = visible("String.IsEqual(%s,settings)" % PAGE)
    return "\n".join([
        '<control type="list" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<onleft>%d</onleft><onup>%d</onup><ondown>%d</ondown><orientation>vertical</orientation>'
        '<scrolltime tween="cubic" easing="out">200</scrolltime>%s\n'
        '<itemlayout width="%d" height="%d">\n%s\n</itemlayout>\n<focusedlayout width="%d" height="%d">\n%s\n'
        '</focusedlayout>\n</control>'
        % (L.SETTINGS, L.CONTENT_X, L.GRID_TOP, w, 1080 - L.GRID_TOP - 40, L.SIDEBAR_LIST, L.SETTINGS_REDRAW,
           L.SETTINGS_REDRAW, shown,
           w, h, row(False), w, h, row(True)),
        '<control type="textbox"><left>%d</left><top>%d</top><width>%d</width><height>400</height><font>font12</font>'
        '<textcolor>%s</textcolor><label>$INFO[Container(%d).ListItem.Property(help)]</label>%s</control>'
        % (L.CONTENT_X + w + L.SETTINGS_HELP, L.GRID_TOP + 6, 1920 - (L.CONTENT_X + w + L.SETTINGS_HELP) - 80,
           MUTED, L.SETTINGS, shown),
        # hidden for a frame only (see gui.Window.redraw)
        '<control type="image" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texture colordiffuse="00FFFFFF">kodeck-white.png</texture>%s</control>'
        % (L.SETTINGS_REDRAW, L.CONTENT_X, L.GRID_TOP, w, 1080 - L.GRID_TOP - 40, REDRAWN),
    ])


def value_and_switch(value, switch, value_shown):
    """A settings row's value (right-aligned) and its switch's picture, from these infolabels."""
    w, h = L.SETTINGS_ROW
    return [
        label(w - 28 - 460, 0, 460, h, "$INFO[%s]" % value, "font12", MUTED,
              "<align>right</align><aligny>center</aligny>" + visible(value_shown)),
        '<control type="image"><left>%d</left><top>%d</top><width>68</width><height>36</height>'
        '<texture>$INFO[%s]</texture></control>' % (w - 28 - 68, (h - 36) // 2, switch),
    ]


def preview(control_id, tile_size, name):
    """A focused tile's preview: a frame (a picture of its own, cut out of its sheet by kodeck/sheets.py) in the
    tile's rounded shape, the tile's mark once more over that, and the ring around it; the window says where the tile
    is."""
    w, h = tile_size
    return ('<control type="group" id="%d"><left>0</left><top>0</top>%s'
            '<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<aspectratio>scale</aspectratio><texture diffuse="kodeck-mask-%s.png">$INFO[Window.Property(kodeck.frame)]'
            '</texture></control>%s'
            '<control type="image"><left>0</left><top>0</top><width>%d</width><height>%d</height>'
            '<texture colordiffuse="%s">kodeck-focus-%s.png</texture></control></control>'
            % (control_id, visible("String.IsEqual(Window.Property(kodeck.preview),%d)" % control_id) + at("kodeck.at.tile"),
               L.RING, L.RING, w, h, name,
               "".join(service_mark(L.RING + w - L.BADGE_INSET - L.MARK, L.RING + L.BADGE_INSET, L.MARK,
                                    "Window.Property(kodeck.framemark)")),
               w + 2 * L.RING, h + 2 * L.RING, ACCENT, name))


def focus_badge():
    """The focused running recording's badge (LIVE, or its state, counting down), which the window places over the
    tile with its latest picture (see gui.py)."""
    live = visible("String.IsEqual(Window.Property(kodeck.focuslive),true)")
    parts = ['<control type="image"><left>0</left><top>0</top><width>86</width><height>34</height>'
             '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>' % (LIVE, live),
             label(0, 0, 86, 34, s(30400), "font_flag", TEXT, "<align>center</align><aligny>center</aligny>" + live)]
    parts += state_badges(0, 0, L.badge_room(L.ROW_TILE[0]), "Window.Property(kodeck.focusstate)",
                          "Window.Property(kodeck.focusstatesize)")
    return ('<control type="group"><left>0</left><top>0</top>%s\n%s\n</control>'
            % (visible("!String.IsEmpty(Window.Property(kodeck.focusstate)) | "
                       "String.IsEqual(Window.Property(kodeck.focuslive),true)") + at("kodeck.at.badge"), "\n".join(parts)))


def sidebar():
    is_page = "String.IsEqual(Window(Home).Property(kodeck.nav),ListItem.Property(page))"
    opened = "Control.HasFocus(%d)" % L.SIDEBAR_LIST

    def item(focused):
        parts = []
        if focused:
            parts.append('<control type="image"><left>18</left><top>12</top><width>%d</width><height>68</height>'
                         '<texture border="20" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
                         % (L.SIDEBAR_OPEN - 36, ACCENT, visible(opened)))
        parts += [
            image(0, 24, 6, 44, "kodeck-white.png", ACCENT, visible(is_page + " + !" + opened)),
            image(38, 24, 44, 44, "$INFO[ListItem.Art(icon)]", TEXT, visible(is_page + (" | " + opened if focused else ""))),
            image(38, 24, 44, 44, "$INFO[ListItem.Art(icon)]", MUTED,
                  visible("!" + is_page + (" + !" + opened if focused else ""))),
            label(112, 24, L.SIDEBAR_OPEN - 140, 44, "$INFO[ListItem.Label]", "font13", TEXT if focused else MUTED,
                  "<aligny>center</aligny>" + visible(opened)),
        ]
        return "\n".join(parts)

    return "\n".join([
        image(0, 0, L.SIDEBAR, 1080, "kodeck-white.png", SIDEBAR_COLOR),
        image(0, 0, 1920, 1080, "kodeck-white.png", "B0000000",
              visible(opened) + '<animation effect="fade" time="200">VisibleChange</animation>'),
        message(L.SIDEBAR_OPEN + 60, 1920 - L.SIDEBAR_OPEN - 120, True),
        image(0, 0, L.SIDEBAR_OPEN, 1080, "kodeck-white.png", SIDEBAR_COLOR,
              visible(opened) + '<animation effect="slide" start="%d,0" end="0,0" time="200" tween="cubic" easing="out">'
              'Visible</animation><animation effect="fade" time="150">Hidden</animation>' % (L.SIDEBAR - L.SIDEBAR_OPEN)),
        image(30, 46, 60, 60, "kodeck-logo.png"),
        label(112, 50, 240, 52, "Kodeck", "font30_title", TEXT, "<aligny>center</aligny>" + visible(opened)),
        '<control type="list" id="%d"><left>0</left><top>170</top><width>%d</width><height>800</height>'
        '<orientation>vertical</orientation><scrolltime>0</scrolltime>\n'
        '<itemlayout width="%d" height="92">\n%s\n</itemlayout>\n<focusedlayout width="%d" height="92">\n%s\n'
        '</focusedlayout>\n</control>'
        % (L.SIDEBAR_LIST, L.SIDEBAR_OPEN, L.SIDEBAR_OPEN, item(False), L.SIDEBAR_OPEN, item(True)),
    ])


def main_window():
    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- written by tools/make_skin.py -->
<window>
<defaultcontrol always="true">%d</defaultcontrol>
<animation type="WindowOpen" reversible="false"><effect type="fade" start="0" end="100" time="200"/></animation>
<controls>
%s
%s
%s
%s
%s
%s
%s
</controls>
</window>
""" % (L.SIDEBAR_LIST, image(0, 0, 1920, 1080, "kodeck-white.png", BACKGROUND), home(), grid_pages(),
       preview(L.PREVIEW_ROW, L.ROW_TILE, "row"), preview(L.PREVIEW_GRID, L.GRID_TILE, "grid"), focus_badge(),
       sidebar() + "\n" + toast(960))


def detail_window():
    buttons = "\n".join(
        ('<control type="button" id="%d"><width>%d</width><height>76</height><font>font13</font>'
         '<align>center</align><aligny>center</aligny><textcolor>%s</textcolor><focusedcolor>%s</focusedcolor>'
         '<texturefocus border="20" colordiffuse="%s">kodeck-pill.png</texturefocus>'
         '<texturenofocus border="20" colordiffuse="FF2A2B31">kodeck-pill.png</texturenofocus>'
         '<label>$INFO[Window.Property(kodeck.button%d)]</label><ondown>70</ondown>%s</control>'
         % (control_id, width, TEXT, TEXT, ACCENT, control_id, visibility))
        # the first is always there, so the page can focus it while it opens
        for control_id, width, visibility in (
            (60, 420, ""), (61, 340, visible("!String.IsEmpty(Window.Property(kodeck.button61))")),
            (62, 380, visible("!String.IsEmpty(Window.Property(kodeck.button62))")),
            (63, 380, visible("!String.IsEmpty(Window.Property(kodeck.button63))"))))
    chapter = (label(20, 18, 260, 32, "$INFO[ListItem.Label2]", "font12", ACCENT)
               + label(20, 52, 260, 60, "$INFO[ListItem.Label]", "font12", TEXT, "<wrapmultiline>true</wrapmultiline>"))
    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- written by tools/make_skin.py -->
<window>
<defaultcontrol always="true">60</defaultcontrol>
<animation type="WindowOpen" reversible="false"><effect type="fade" start="0" end="100" time="200"/></animation>
<animation type="WindowClose" reversible="false"><effect type="fade" start="100" end="0" time="150"/></animation>
<controls>
%(background)s
<control type="image"><left>560</left><top>0</top><width>1360</width><height>765</height><aspectratio>scale</aspectratio>
<texture background="true">$INFO[Window.Property(kodeck.picture)]</texture></control>
%(fade)s
%(channel_picture)s
%(channel)s
%(live)s
%(live_label)s
<control type="textbox" id="81"><left>120</left><top>240</top><width>1080</width><height>122</height><font>font45_title</font>
<textcolor>%(text)s</textcolor><label>$INFO[Window.Property(kodeck.title)]</label>
<visible>String.IsEmpty(Window.Property(kodeck.longtitle))</visible></control>
<control type="textbox" id="83"><left>120</left><top>240</top><width>1080</width><height>122</height><font>font30_title</font>
<textcolor>%(text)s</textcolor><label>$INFO[Window.Property(kodeck.title)]</label>
<visible>!String.IsEmpty(Window.Property(kodeck.longtitle))</visible></control>
%(meta)s
<control type="textbox" id="82"><left>120</left><top>450</top><width>1000</width><height>102</height><font>font12</font>
<textcolor>%(muted)s</textcolor><label>$INFO[Window.Property(kodeck.plot)]</label>%(scroll)s</control>
<control type="progress" id="80"><left>120</left><top>586</top><width>480</width><height>6</height>
<texturebg colordiffuse="44FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%(accent)s">kodeck-white.png</midtexture>
<visible>!String.IsEmpty(Window.Property(kodeck.percent))</visible></control>
<control type="grouplist" id="50"><left>120</left><top>620</top><width>1700</width><height>80</height>
<orientation>horizontal</orientation><itemgap>24</itemgap><ondown>70</ondown>
%(buttons)s
</control>
%(chapters_label)s
<control type="list" id="70"><left>120</left><top>800</top><width>1800</width><height>140</height>
<orientation>horizontal</orientation><onup>50</onup><scrolltime tween="cubic" easing="out">200</scrolltime>
<visible>Integer.IsGreater(Container(70).NumItems,0)</visible>
<itemlayout width="316" height="140">
<control type="image"><left>0</left><top>0</top><width>300</width><height>130</height>
<texture border="20" colordiffuse="FF1E1F24">kodeck-pill.png</texture></control>
%(chapter)s
</itemlayout>
<focusedlayout width="316" height="140">
<control type="image"><left>0</left><top>0</top><width>300</width><height>130</height>
<texture border="20" colordiffuse="FF1E1F24">kodeck-pill.png</texture><visible>!Control.HasFocus(70)</visible></control>
<control type="image"><left>0</left><top>0</top><width>300</width><height>130</height>
<texture border="20" colordiffuse="%(accent)s">kodeck-pill.png</texture><visible>Control.HasFocus(70)</visible></control>
%(chapter)s
</focusedlayout>
</control>
%(toast)s
</controls>
</window>
""" % {
        # twice: Kodi draws a dialog's picture a little see-through (about 6 %), and what is behind the page (the
        # window's tiles, bright ones most) showed faintly through one
        "background": image(0, 0, 1920, 1080, "kodeck-white.png", BACKGROUND) * 2,
        "fade": image(560, 0, 1360, 765, "kodeck-fade.png"),
        "channel_picture": channel_picture(120, 150),
        "channel": label(204, 150, 900, 64, "$INFO[Window.Property(kodeck.channel)]", "font13", TEXT,
                         "<aligny>center</aligny>"),
        "live": '<control type="image"><left>120</left><top>96</top><width>86</width><height>34</height>'
                '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
                % (LIVE, visible("String.IsEqual(Window.Property(kodeck.live),true)")),
        "live_label": label(120, 96, 86, 34, s(30400), "font_flag", TEXT, "<align>center</align><aligny>center</aligny>"
                            + visible("String.IsEqual(Window.Property(kodeck.live),true)"))
                      + "\n" + "\n".join(state_badges(120, 96, 600, "Window.Property(kodeck.state)",
                                                     "Window.Property(kodeck.statesize)")),
        "meta": label(120, 396, 1200, 40, "$INFO[Window.Property(kodeck.meta)]", "font13", MUTED),
        "buttons": buttons,
        "chapters_label": label(120, 746, 600, 44, s(30034), "font25_title", TEXT,
                                visible("Integer.IsGreater(Container(70).NumItems,0)")),
        "chapter": chapter,
        "text": TEXT, "muted": MUTED, "accent": ACCENT, "toast": toast(960),
        # the boxes get their heights from the skin's font (detail.HEIGHTS): whole lines. A long title goes in a smaller
        # font and is cut to its lines there; a long summary scrolls by
        "scroll": '<autoscroll delay="5000" time="2500" repeat="6000">true</autoscroll>',
    }


def held_message(frame, prop):
    """While a running recording's playback waits for its stream (kodeck/live.py): over the video, the frame it
    stopped at in grey (or the paused video, where Kodi gives no frame), dimmed, and a message with Tapedeck's state of
    the recording in its middle; outside the controls' group, so it stays when they fade."""
    vx, vy, vw, vh = frame.video
    still = prop("kodeck.heldstill")
    warn = "String.IsEqual(%s,1)" % prop("kodeck.heldwarn")
    w, h = 920, 230
    x, y = vx + (vw - w) // 2, vy + (vh - h) // 2 - 60  # a little up, clear of the controls at the bottom
    return "\n".join([
        '<control type="group">' + visible("String.IsEqual(%s,1)" % prop("kodeck.held"))
        + '<animation effect="fade" time="300">VisibleChange</animation>',
        image(vx, vy, vw, vh, "kodeck-white.png", "FF000000", visible("!String.IsEmpty(%s)" % still)),
        '<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<aspectratio>keep</aspectratio><texture>$INFO[%s]</texture></control>' % (vx, vy, vw, vh, still),
        image(vx, vy, vw, vh, "kodeck-white.png", "8C000000"),
        '<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texture border="20" colordiffuse="E6111215">kodeck-pill.png</texture></control>' % (x, y, w, h),
        label(x, y + 34, w, 56, s(30532), "font30_title", TEXT, "<align>center</align>"),
        label(x + 30, y + 100, w - 60, 44, "$INFO[%s]" % prop("kodeck.heldstate"), "font13", WARN,
              "<align>center</align>" + visible(warn)),
        label(x + 30, y + 100, w - 60, 44, "$INFO[%s]" % prop("kodeck.heldstate"), "font13", MUTED,
              "<align>center</align>" + visible("!" + warn)),
        label(x + 30, y + 156, w - 60, 40, s(30533), "font12", MUTED, "<align>center</align>"),
        '</control>',
    ])


def chat_badges(line):
    """The places for the badges line number `line` begins with, over the blanks its label has for them. Each is looked
    at only once the one before it has its picture."""
    places = ""
    for n in reversed(range(L.CHAT_BADGES)):
        name = "Window.Property(kodeck.chat.badge%d.%d)" % (line, n)
        there = "!String.IsEmpty(%s)" % name
        if n == 0:
            there = "!String.IsEmpty(Window.Property(kodeck.chat.line%d)) + %s" % (line, there)
        places = '<control type="group">%s%s%s</control>' % (visible(there), image(
            n * L.CHAT_BADGE_STEP, (L.CHAT_LINE - L.CHAT_BADGE) // 2, L.CHAT_BADGE, L.CHAT_BADGE, "$INFO[%s]" % name,
            extra="<aspectratio>keep</aspectratio>"), places)
    return places


def chat_lines(rows, width):
    """The chat's lines, `rows` of which are shown: a label more than that, each with its places for badges, and pictures
    for their emotes, over the blanks the labels have for them. The player's properties say which is where
    (kodeck/chatview.py, layout.chat_scrolled and layout.chat_emote)."""
    line, ring = L.CHAT_LINE, rows + 1
    bits = (2 * ring - 1).bit_length()
    labels = ['<control type="group"><top>%d</top>%s%s%s</control>'
              % (i * line, slides("kodeck.chat.at", ("w" + L.DIGITS[i], 0, ring * line)),
                 label(0, 0, width, line, "$INFO[Window.Property(kodeck.chat.line%d)]" % i, "font10", TEXT,
                       "<aligny>center</aligny>"), chat_badges(i))
              for i in range(ring)]
    pictures = []
    for i in range(rows * L.CHAT_EMOTES_A_LINE):
        name, top = "kodeck.chat.emote%d" % i, (line - L.CHAT_EMOTE) // 2
        steps = [("x%x" % bit, 1 << bit, 0) for bit in range(width.bit_length())]
        steps += [("r%x" % bit, 0, line << bit) for bit in range(bits)]
        pictures.append(
            # without a picture nothing of it is looked at
            '<control type="group">%s<control type="image"><left>0</left><top>%d</top><width>%d</width><height>%d</height>'
            '<aspectratio align="left">keep</aspectratio><texture>$INFO[Window.Property(%s)]</texture>%s'
            '<animation effect="slide" end="0,%d" time="0" condition="String.Contains(Window.Property(%s.at),h) + '
            'String.Contains(Window.Property(kodeck.chat.at),z)">Conditional</animation></control></control>'
            % (visible("!String.IsEmpty(Window.Property(%s))" % name), top, width, L.CHAT_EMOTE, name,
               slides(name + ".at", *steps), 2 * ring * line, name))
    return ['<control type="group">%s\n%s\n</control>'
            % (slides("kodeck.chat.at", *[("%s%x" % (part, bit), 0, -(line << bit)) for bit in range(bits)]),
               "\n".join(controls)) for part, controls in (("a", labels), ("b", pictures))]


def osd_window(theater):
    """Kodeck's player windows (kodeck/osd.py), each showing the video itself: the recording's status at the top, the
    timeline and buttons at the bottom, which fade out rather than hide, so that they keep focus. With the video over
    the whole screen the chat is a panel at the right when it is on; in theater mode the video is at the left and the
    chat in a column of its own beside it, and the controls go over the video only."""
    frame = L.THEATER if theater else L.OVERLAY
    prop = "Window.Property(%s)".__mod__
    shown = "String.IsEqual(%s,1)" % prop("kodeck.osd")
    seeking = "String.IsEqual(%s,1)" % prop("kodeck.seeking")
    is_live = visible("String.IsEqual(%s,true)" % prop("kodeck.live"))
    timeline_height = L.OSD_TIMELINE_HEIGHT
    cx, cy, cw, ch = frame.chat

    lines, emotes = chat_lines(frame.chat_lines, cw - 44)
    chat = "\n".join([
        '<control type="group"><left>%d</left><top>%d</top>' % (cx, cy),
        "" if theater else visible("String.IsEqual(%s,1)" % prop("kodeck.chat"))
        + '<animation effect="fade" time="200">VisibleChange</animation>',
        image(0, 0, cw, ch, "kodeck-white.png", "FF0E0E10")
        if theater else
        '<control type="image"><left>0</left><top>0</top><width>%d</width><height>%d</height>'
        '<texture border="20" colordiffuse="B4000000">kodeck-pill.png</texture></control>' % (cw, ch),
        image(24, 22, 32, 32, "kodeck-osd-chat.png", MUTED),
        label(68, 16, 200, 44, s(30509), "font13", TEXT, "<aligny>center</aligny>"),
        label(cw - 224, 16, 200, 44, "$INFO[System.Time]", "font13", MUTED, "<align>right</align><aligny>center</aligny>")
        if theater else "",
        label(24, 300, cw - 48, 120, "$INFO[%s]" % prop("kodeck.chatnote"), "font12", MUTED,
              "<align>center</align><wrapmultiline>true</wrapmultiline>"),
        # as many lines as the window gives it, the newest at the bottom: the group moves up as lines come
        '<control type="group"><left>%d</left><top>%d</top>\n%s\n%s\n</control>' % (L.CHAT_LEFT, L.CHAT_TOP, lines, emotes),
        '</control>',
    ])

    bw, bh = L.OSD_BUTTON
    button_layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        parts = []
        if focused:
            parts.append('<control type="image"><left>%d</left><top>0</top><width>80</width><height>80</height>'
                         '<texture colordiffuse="%s">kodeck-dot.png</texture>%s</control>'
                         % ((bw - 80) // 2, ACCENT, visible("Control.HasFocus(%d)" % L.OSD_BUTTONS)))
        off = "String.IsEqual(ListItem.Property(off),true)"
        parts.append(image((bw - 48) // 2, 16, 48, 48, "$INFO[ListItem.Art(icon)]", TEXT if focused else "D8FFFFFF",
                           visible("!" + off)))
        parts.append(image((bw - 48) // 2, 16, 48, 48, "$INFO[ListItem.Art(icon)]", "50FFFFFF", visible(off)))
        button_layouts.append('<%s width="%d" height="%d">%s</%s>' % (tag, bw, bh, "".join(parts), tag))
    count = len(L.osd_buttons(theater))
    buttons = ('<control type="list" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
               '<orientation>horizontal</orientation><onup>%d</onup><scrolltime>0</scrolltime>\n%s\n</control>'
               % (L.OSD_BUTTONS, frame.x - (bw - 80) // 2, frame.buttons_y, bw * count, bh, L.OSD_SEEKBAR,
                  "\n".join(button_layouts)))
    focused_button = "$INFO[Container(%d).ListItem.Label]" % L.OSD_BUTTONS
    if theater:
        # no room beside the buttons: the focused one's name goes between the times
        button_name = label(frame.x + 400, frame.times_y, frame.width - 800, 36, focused_button, "font12", TEXT,
                            "<align>center</align>" + visible("Control.HasFocus(%d)" % L.OSD_BUTTONS))
    else:
        left = frame.x + (bw - 80) // 2 + bw * count
        button_name = label(left, frame.buttons_y + 20, 1900 - left, 40, focused_button,
                            "font12", TEXT, "<aligny>center</aligny>" + visible("Control.HasFocus(%d)" % L.OSD_BUTTONS))

    right = frame.x + frame.width  # the right edge of the controls
    status = [
        image(0, 0, frame.video[2] if theater else 1920, 320, "kodeck-shade-top.png"),
        image(0, 640, frame.video[2] if theater else 1920, 440, "kodeck-shade-bottom.png"),
        channel_picture(frame.x, 56),
        label(frame.x + 84, 56, 900, 64, "$INFO[%s]" % prop("kodeck.channel"), "font13", TEXT,
              "<aligny>center</aligny>"),
        label(frame.x, 136, frame.width - 360, 60, "$INFO[%s]" % prop("kodeck.title"), "font30_title", TEXT),
        label(frame.x, 200, frame.width - 360, 40, "$INFO[%s]" % prop("kodeck.chapter"), "font13", ACCENT),
        # the date and what is known of that moment: under the chapter, or in its place where there is none (a
        # recording without chapters, such as a Chaturbate room's), rather than below a gap
        *[label(frame.x, top, frame.width - 200, 36, "$INFO[%s]$INFO[%s, · ]" % (prop("kodeck.meta"), prop("kodeck.stats")),
                "font12", MUTED, visible(shown_when % prop("kodeck.chapter")))
          for top, shown_when in ((244, "!String.IsEmpty(%s)"), (204, "String.IsEmpty(%s)"))],
        # theater mode has the clock over its chat
        "" if theater else label(right - 400, 50, 400, 56, "$INFO[System.Time]", "font30_title", TEXT,
                                 "<align>right</align>"),
        label(right - 400, 108 if not theater else 64, 400, 36, "$INFO[%s]" % prop("kodeck.ends"), "font12", MUTED,
              "<align>right</align>"),
        # red at the live point, grey behind it
        '<control type="image"><left>%d</left><top>%d</top><width>86</width><height>34</height>'
        '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
        % (right - 86, 110 if not theater else 64, LIVE,
           is_live.replace("</visible>", " + String.IsEqual(%s,1)</visible>" % prop("kodeck.atedge"))),
        '<control type="image"><left>%d</left><top>%d</top><width>86</width><height>34</height>'
        '<texture border="17" colordiffuse="FF55575E">kodeck-pill.png</texture>%s</control>'
        % (right - 86, 110 if not theater else 64,
           is_live.replace("</visible>", " + !String.IsEqual(%s,1)</visible>" % prop("kodeck.atedge"))),
        label(right - 86, 110 if not theater else 64, 86, 34, s(30400), "font_flag", TEXT,
              "<align>center</align><aligny>center</aligny>" + is_live),
    ]

    knob, ring = L.OSD_KNOB_SIZE, L.OSD_KNOB_RING_SIZE
    controls = [
        # the video itself, in place of Kodi's fullscreen video
        image(0, 0, 1920, 1080, "kodeck-white.png", "FF000000"),
        '<control type="videowindow"><left>%d</left><top>%d</top><width>%d</width><height>%d</height></control>'
        % frame.video,
        held_message(frame, prop),
        chat,
        '<control type="group">',
        '<animation effect="fade" start="100" end="0" time="250" condition="!%s">Conditional</animation>' % shown,
        *status,
        # the timeline: Kodi's progress under the picture of the chat's activity and the markers
        image(frame.x, frame.track_y, frame.width, L.OSD_TRACK, "kodeck-white.png", "40FFFFFF"),
        '<control type="progress" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texturebg colordiffuse="00FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%s">kodeck-white.png'
        '</midtexture></control>' % (L.OSD_PROGRESS, frame.x, frame.track_y, frame.width, L.OSD_TRACK, ACCENT),
        image(frame.x, frame.timeline_y, frame.width, timeline_height, "$INFO[%s]" % prop("kodeck.timeline")),
        '<control type="group">' + at("kodeck.at.knob", y=False),
        image(frame.x - ring // 2, frame.track_y + (L.OSD_TRACK - ring) // 2, ring, ring, "kodeck-dot.png", ACCENT,
              visible("Control.HasFocus(%d) + !%s" % (L.OSD_SEEKBAR, seeking))),
        image(frame.x - knob // 2, frame.track_y + (L.OSD_TRACK - knob) // 2, knob, knob, "kodeck-dot.png", TEXT),
        '</control>',
        # the track has focus through this button over it
        '<control type="button" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texturefocus></texturefocus><texturenofocus></texturenofocus><label></label><ondown>%d</ondown></control>'
        % (L.OSD_SEEKBAR, frame.x, frame.timeline_y, frame.width, timeline_height, L.OSD_BUTTONS),
        label(frame.x, frame.times_y, 400, 36, "$INFO[%s]" % prop("kodeck.position"), "font12", TEXT),
        label(frame.x + frame.width - 400, frame.times_y, 400, 36, "$INFO[%s]" % prop("kodeck.remaining"), "font12",
              MUTED, "<align>right</align>"),
        # where a seek goes, and its frame
        image(frame.x - 2, frame.timeline_y - 8, 4, timeline_height + 8, "kodeck-white.png", TEXT,
              visible(seeking) + at("kodeck.at.cursor", y=False)),
        '<control type="group"><left>0</left><top>%d</top>' % frame.preview_y,
        visible(seeking) + at("kodeck.at.preview", y=False),
        '<control type="image"><left>-4</left><top>-4</top><width>%d</width><height>%d</height>'
        '<texture border="20" colordiffuse="FF000000">kodeck-pill.png</texture></control>'
        % (L.OSD_PREVIEW[0] + 8, L.OSD_PREVIEW[1] + 92),
        image(0, 0, L.OSD_PREVIEW[0], L.OSD_PREVIEW[1], "$INFO[%s]" % prop("kodeck.frame"),
              extra="<aspectratio>scale</aspectratio>" + visible("String.IsEqual(%s,1)" % prop("kodeck.previewready"))),
        label(0, L.OSD_PREVIEW[1] + 8, L.OSD_PREVIEW[0], 40, "$INFO[%s]" % prop("kodeck.seektime"), "font13", TEXT,
              "<align>center</align>"),
        label(0, L.OSD_PREVIEW[1] + 46, L.OSD_PREVIEW[0], 30, "$INFO[%s]" % prop("kodeck.seekchapter"), "font10", MUTED,
              "<align>center</align>"),
        '</control>',
        buttons,
        button_name,
        '</control>',
        toast(frame.video[2] // 2),
    ]
    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- written by tools/make_skin.py -->
<window>
<defaultcontrol always="true">%d</defaultcontrol>
<controls>
%s
</controls>
</window>
""" % (L.OSD_SEEKBAR, "\n".join(c for c in controls if c))


ROWS = "String.IsEqual(Window.Property(kodeck.rows),%d)"  # how many options a box has


def dialog(default, controls):
    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- written by tools/make_skin.py -->
<window>
<defaultcontrol always="true">%d</defaultcontrol>
<animation type="WindowOpen" reversible="false"><effect type="fade" start="0" end="100" time="150"/></animation>
<animation type="WindowClose" reversible="false"><effect type="fade" start="100" end="0" time="120"/></animation>
<controls>
%s
</controls>
</window>
""" % (default, "\n".join(controls))


def pill(left, top, width, height, color, extra=""):
    return ('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<texture border="20" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
            % (left, top, width, height, color, extra))


def toast(middle):
    """A note for a few seconds at the top of a window, around `middle` (see kodi.notify): over all of it."""
    note = "Window(Home).Property(kodeck.toast%s)".__mod__
    fine, short = "String.IsEmpty(%s)" % note(".error"), "String.IsEmpty(%s)" % note(".long")
    parts = []
    for (width, height), when in zip(L.TOASTS, (short, "!" + short)):
        parts += [
            '<control type="group"><left>%d</left><top>%d</top>%s<animation effect="fade" time="200">VisibleChange'
            '</animation>' % (middle - width // 2, L.TOAST_TOP, visible("!String.IsEmpty(%s) + %s" % (note(""), when))),
            pill(0, 0, width, height, "F22E2F36"),
            *['<control type="image"><left>30</left><top>%d</top><width>16</width><height>16</height>'
              '<texture colordiffuse="%s">kodeck-dot.png</texture>%s</control>' % ((height - 16) // 2, color, visible(kind))
              for color, kind in ((ACCENT, fine), (LIVE, "!" + fine))],
            label(66, 0, width - 96, height, "$INFO[%s]" % note(""), "font12", TEXT,
                  "<aligny>center</aligny><wrapmultiline>true</wrapmultiline>"),
            '</control>',
        ]
    return "\n".join(parts)


def pill_button(control_id, left, top, width, height, text, extra=""):
    return ('<control type="button" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<font>font13</font><align>center</align><aligny>center</aligny><textcolor>%s</textcolor>'
            '<focusedcolor>%s</focusedcolor><texturefocus border="20" colordiffuse="%s">kodeck-pill.png</texturefocus>'
            '<texturenofocus border="20" colordiffuse="FF33363D">kodeck-pill.png</texturenofocus><label>%s</label>%s'
            '</control>' % (control_id, left, top, width, height, TEXT, TEXT, ACCENT, text, extra))


def message_window():
    """Kodeck's box for a message or a question (kodeck/pickers.py): one button, or two where there is a no."""
    width, height = L.MESSAGE
    two = "!String.IsEmpty(Window.Property(kodeck.no))"
    button = (width - 120 - 24) // 2
    return dialog(L.MESSAGE_YES, [
        image(0, 0, 1920, 1080, "kodeck-white.png", "C0000000"),
        '<control type="group"><left>%d</left><top>%d</top>' % ((1920 - width) // 2, (1080 - height) // 2),
        pill(0, 0, width, height, "FF1C1D21"),
        label(60, 40, width - 120, 50, "$INFO[Window.Property(kodeck.heading)]", "font30_title"),
        '<control type="textbox"><left>60</left><top>108</top><width>%d</width><height>124</height><font>font13</font>'
        '<textcolor>%s</textcolor><label>$INFO[Window.Property(kodeck.text)]</label>'
        '<autoscroll delay="5000" time="2500" repeat="6000">true</autoscroll></control>' % (width - 120, LINK_TEXT),
        pill_button(L.MESSAGE_YES, 60, height - 108, button, 68, "$INFO[Window.Property(kodeck.yes)]",
                    "<onright>%d</onright>" % L.MESSAGE_NO),
        pill_button(L.MESSAGE_NO, 60 + button + 24, height - 108, button, 68, "$INFO[Window.Property(kodeck.no)]",
                    "<onleft>%d</onleft>%s" % (L.MESSAGE_YES, visible(two))),
        '</control>',
    ])


def chooser_window():
    """Kodeck's list to choose from (kodeck/pickers.py), in the middle of the screen, as high as its options: there is
    a background for each number of them. It shows only once that is known (kodeck.placed)."""
    width, row = L.CHOOSER_WIDTH, L.CHOOSER_ROW
    heights = {count: L.CHOOSER_TOP + count * row + L.CHOOSER_PADDING for count in range(1, L.CHOOSER_SHOWN + 1)}
    inner = width - 2 * L.CHOOSER_PADDING
    container = "Container(%d)" % L.CHOOSER_LIST
    layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        parts = [pill(0, 0, inner, row, ACCENT, visible("Control.HasFocus(%d)" % L.CHOOSER_LIST))] if focused else []
        parts += [
            label(28, 0, inner - 240, row, "$INFO[ListItem.Label]", "font13", TEXT,
                  "<aligny>center</aligny>" + ("<scroll>true</scroll>" if focused else "")),
            label(inner - 188, 0, 160, row, "$INFO[ListItem.Label2]", "font12", TEXT if focused else MUTED,
                  "<align>right</align><aligny>center</aligny>"),
        ]
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>' % (tag, inner, row, "\n".join(parts), tag))
    return dialog(L.CHOOSER_LIST, [
        image(0, 0, 1920, 1080, "kodeck-white.png", "80000000"),
        '<control type="group"><left>%d</left><top>%d</top>%s%s' % (
            (1920 - width) // 2, (1080 - heights[L.CHOOSER_SHOWN]) // 2,
            visible("!String.IsEmpty(Window.Property(kodeck.placed))"),
            "".join('<animation effect="slide" end="0,%d" time="0" condition="%s">Conditional</animation>'
                    % ((heights[L.CHOOSER_SHOWN] - height) // 2, ROWS % count) for count, height in heights.items())),
        *[pill(0, 0, width, height, "FF1C1D21", visible(ROWS % count)) for count, height in heights.items()],
        label(L.CHOOSER_PADDING + 28, 0, inner - 240, L.CHOOSER_TOP, "$INFO[Window.Property(kodeck.heading)]",
              "font30_title", TEXT, "<aligny>center</aligny>"),
        # where one is in a list longer than what it shows
        label(L.CHOOSER_PADDING + inner - 188, 0, 160, L.CHOOSER_TOP, "$INFO[%s.CurrentItem] / $INFO[%s.NumItems]"
              % (container, container), "font12", MUTED, "<align>right</align><aligny>center</aligny>"
              + visible("Integer.IsGreater(%s.NumItems,%d)" % (container, L.CHOOSER_SHOWN))),
        '<control type="list" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<orientation>vertical</orientation><scrolltime tween="cubic" easing="out">150</scrolltime>\n%s\n</control>'
        % (L.CHOOSER_LIST, L.CHOOSER_PADDING, L.CHOOSER_TOP, inner, L.CHOOSER_SHOWN * row, "\n".join(layouts)),
        '</control>',
    ])


def choice_window():
    """Kodeck's dropdown (kodeck/pickers.py): a settings row's options in a box at the row, as high as they are (a
    background for each number of them); it shows only once both are known (kodeck.placed), so it never flashes
    elsewhere first."""
    w, h, pad = L.CHOICE_WIDTH, L.CHOICE_ROW, L.CHOICE_PADDING
    current = "!String.IsEmpty(ListItem.Property(current))"
    layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        parts = []
        if focused:
            parts.append(pill(0, 0, w - 2 * pad, h, ACCENT, visible("Control.HasFocus(%d)" % L.CHOICE_LIST)))
        parts += [
            label(24, 0, w - 2 * pad - 80, h, "$INFO[ListItem.Label]", "font13", TEXT, "<aligny>center</aligny>"),
            '<control type="image"><left>%d</left><top>%d</top><width>16</width><height>16</height>'
            '<texture colordiffuse="%s">kodeck-dot.png</texture>%s</control>'
            % (w - 2 * pad - 40, (h - 16) // 2, TEXT if focused else ACCENT, visible(current)),
        ]
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>' % (tag, w - 2 * pad, h, "\n".join(parts), tag))
    return dialog(L.CHOICE_LIST, [
        image(0, 0, 1920, 1080, "kodeck-white.png", "60000000"),
        '<control type="group"><left>0</left><top>0</top>%s%s' % (
            visible("!String.IsEmpty(Window.Property(kodeck.placed))"), at("kodeck.at.box")),
        *[pill(0, 0, w, count * h + 2 * pad, "FF2E2F36", visible(ROWS % count)) for count in range(1, L.CHOICE_MOST + 1)],
        '<control type="list" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<orientation>vertical</orientation><scrolltime>0</scrolltime>\n%s\n</control>'
        % (L.CHOICE_LIST, pad, pad, w - 2 * pad, h * L.CHOICE_MOST, "\n".join(layouts)),
        '</control>',
    ])


def nearest(middle, controls):
    """The id of the one of `controls` (id, middle) over or under a place."""
    return min(controls, key=lambda control: abs(control[1] - middle))[0]


def keyboard_window():
    """Kodeck's keyboard (kodeck/pickers.py): a heading, the text field, the keys of kodeck/entry.py and a row of buttons
    under them. Every key is a button of its own, with its way to each side written here, so that Kodi moves the focus
    itself: up from the first row to the field, down from the last one to the button under the key, up from a button to
    the key over it."""
    left, top, width, height = L.KEYBOARD
    inner = width - 100
    key_w, key_h = L.KEY
    columns, rows = entry.COLUMNS, entry.ROWS
    keys_top = 236
    bar_top = keys_top + rows * key_h + 24

    def button(control_id, x, y, w, h, text, ways):
        return ('<control type="button" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
                '<font>font13</font><align>center</align><aligny>center</aligny><textcolor>%s</textcolor>'
                '<focusedcolor>%s</focusedcolor><texturefocus border="20" colordiffuse="%s">kodeck-pill.png</texturefocus>'
                '<texturenofocus border="20" colordiffuse="FF2A2B31">kodeck-pill.png</texturenofocus><label>%s</label>%s'
                '</control>' % (control_id, x, y, w, h, TEXT, TEXT, ACCENT, text,
                                "".join("<%s>%d</%s>" % (way, target, way) for way, target in ways if target)))

    bar, x = [], 50  # (id, its text, left, width)
    for control_id, string_id, button_w in L.KEYBOARD_BUTTONS:
        bar.append((control_id, s(string_id) if string_id else "$INFO[Window.Property(kodeck.layer)]", x, button_w))
        x += button_w + L.KEYBOARD_BUTTON_GAP
    middles = [(control_id, x + button_w / 2) for control_id, _, x, button_w in bar]
    last_row = [(L.KEYBOARD_KEYS + (rows - 1) * columns + column, 50 + (column + 0.5) * key_w) for column in range(columns)]

    controls = []
    for index in range(rows * columns):
        row, column = divmod(index, columns)
        key_id = L.KEYBOARD_KEYS + index
        ways = [("onleft", key_id - 1 if column else None), ("onright", key_id + 1 if column < columns - 1 else None),
                ("onup", key_id - columns if row else L.KEYBOARD_FIELD),
                ("ondown", key_id + columns if row < rows - 1 else nearest(50 + (column + 0.5) * key_w, middles))]
        controls.append(button(key_id, 50 + column * key_w + 4, keys_top + row * key_h + 4, key_w - 8, key_h - 8,
                               "$INFO[Window.Property(kodeck.key.%d)]" % index, ways))
    for index, (control_id, text, x, button_w) in enumerate(bar):
        ways = [("onleft", bar[index - 1][0] if index else None), ("onright", bar[index + 1][0] if index < len(bar) - 1 else None),
                ("onup", nearest(x + button_w / 2, last_row))]
        controls.append(button(control_id, x, bar_top, button_w, 76, text, ways))
    in_field = visible("Control.HasFocus(%d)" % L.KEYBOARD_FIELD)
    return dialog(L.KEYBOARD_KEYS, [
        image(0, 0, 1920, 1080, "kodeck-white.png", "C0000000"),
        '<control type="group"><left>%d</left><top>%d</top>' % (left, top),
        pill(0, 0, width, height, "FF1C1D21"),
        label(50, 36, inner, 50, "", "font30_title", TEXT, control_id=L.KEYBOARD_HEADING),
        pill(46, 102, inner + 8, 88, ACCENT, in_field),
        '<control type="edit" id="%d"><left>50</left><top>106</top><width>%d</width><height>80</height>'
        '<font>font13</font><textcolor>%s</textcolor><focusedcolor>%s</focusedcolor><textoffsetx>28</textoffsetx>'
        '<aligny>center</aligny><texturefocus border="20" colordiffuse="FF111215">kodeck-pill.png</texturefocus>'
        '<texturenofocus border="20" colordiffuse="FF111215">kodeck-pill.png</texturenofocus><label></label>'
        '<ondown>%d</ondown></control>' % (L.KEYBOARD_FIELD, inner, TEXT, TEXT, L.KEYBOARD_KEYS),
        label(78, 194, inner - 56, 32, s(30142), "font10", MUTED, "<aligny>center</aligny>" + in_field),
        *controls,
        # a clear cover over all of it, hidden for a frame after a key so that Kodi draws the text and the keys again
        # (see kodi.redraw)
        image(0, 0, width, height, "kodeck-white.png", "00FFFFFF", REDRAWN),
        '</control>',
    ])


def link_window():
    """Linking the device (kodeck/link.py): the code and the address to confirm it at, and both as a QR code, whose
    place stays empty until it is there."""
    here = visible("!String.IsEmpty(Window.Property(kodeck.qr))")
    return dialog(L.LINK_CANCEL, [
        image(0, 0, 1920, 1080, "kodeck-white.png", "C0000000"),
        '<control type="group"><left>310</left><top>230</top>',
        pill(0, 0, 1300, 620, "FF1C1D21"),
        label(60, 50, 700, 50, s(30200), "font30_title"),
        label(60, 140, 700, 40, s(30201), "font13", LINK_TEXT),
        label(60, 185, 740, 50, "", "font30_title", "FFC4B5FD", control_id=L.LINK_ADDRESS),
        label(60, 260, 700, 40, s(30202), "font13", LINK_TEXT),
        label(60, 305, 700, 90, "", "font45_title", TEXT, control_id=L.LINK_CODE),
        label(60, 430, 740, 40, "", "font12", LINK_TEXT, control_id=L.LINK_STATUS),
        pill_button(L.LINK_NEW_CODE, 344, 506, 260, 68, s(30208),
                    "<onleft>%d</onleft>%s" % (L.LINK_CANCEL, visible("!String.IsEmpty(Window.Property(kodeck.expired))"))),
        pill_button(L.LINK_CANCEL, 60, 506, 260, 68, s(30209), "<onright>%d</onright>" % L.LINK_NEW_CODE),
        # twice, as Kodi draws a dialog's pictures a little see-through: the code needs its white
        pill(840, 60, 420, 420, TEXT, here) * 2,
        image(856, 76, 388, 388, "$INFO[Window.Property(kodeck.qr)]", extra="<aspectratio>keep</aspectratio>"),
        label(840, 500, 420, 40, s(30203), "font12", LINK_TEXT, "<align>center</align>" + here),
        '</control>',
    ])


OUT = PLUGIN / "resources" / "skins" / "default" / "1080i"


def windows():
    """Each window's XML by its file's name."""
    return {"script-kodeck-%s.xml" % name: xml for name, xml in (
        ("main", main_window()),
        ("detail", detail_window()),
        ("osd", osd_window(False)),
        ("theater", osd_window(True)),
        ("choice", choice_window()),
        ("keyboard", keyboard_window()),
        ("link", link_window()),
        ("message", message_window()),
        ("chooser", chooser_window()),
    )}


if __name__ == "__main__":
    written = windows()
    for xml in written.values():
        ElementTree.fromstring(xml.encode("utf-8"))  # what is wrong with one is told here: Kodi only shows nothing
    for name, xml in written.items():
        (OUT / name).write_bytes(xml.encode("utf-8"))  # LF as it is, on Windows too
