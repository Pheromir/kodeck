"""Writes Kodeck's window, detail page and player controls (resources/skins/default/1080i) from the sizes in kodeck/layout.py.

Run after changing either; the XML files are committed as written here.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin.video.kodeck"
sys.path.insert(0, str(PLUGIN / "resources" / "lib"))
from kodeck import layout as L  # noqa: E402

ADDON = "plugin.video.kodeck"
BACKGROUND = "FF111215"
SIDEBAR_COLOR = "FF18191D"
PLACEHOLDER = "FF24252B"
TEXT = "FFFFFFFF"
MUTED = "FF9A9CA3"
ACCENT = "FF7C3AED"
LIVE = "FFE5484D"
PAGE = "Window.Property(kodeck.page)"


def s(string_id):
    return "$ADDON[%s %d]" % (ADDON, string_id)


def image(left, top, width, height, texture, color=None, extra=""):
    diffuse = ' colordiffuse="%s"' % color if color else ""
    return ('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<texture%s>%s</texture>%s</control>' % (left, top, width, height, diffuse, texture, extra))


def label(left, top, width, height, text, font, color=TEXT, extra="", control_id=None):
    ident = ' id="%d"' % control_id if control_id else ""
    return ('<control type="label"%s><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<font>%s</font><textcolor>%s</textcolor><label>%s</label>%s</control>'
            % (ident, left, top, width, height, font, color, text, extra))


def visible(condition):
    return "<visible>%s</visible>" % condition


def title_labels(left, top, width, extra, focused, container):
    """A tile's title; on a list's selected tile it scrolls, but only while that list has focus."""
    if not focused:
        return [label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT, extra)]
    has_focus = "Control.HasFocus(%d)" % container
    return [label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT,
                  extra + "<scroll>true</scroll>" + visible(has_focus)),
            label(left, top, width, 36, "$INFO[ListItem.Label]", "font12", TEXT, extra + visible("!" + has_focus))]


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
        '<control type="image"><left>%d</left><top>%d</top><width>118</width><height>34</height>'
        '<texture border="17" colordiffuse="D0000000">kodeck-pill.png</texture>%s</control>'
        % (width - 132, height - 48, visible("!String.IsEmpty(ListItem.Property(length))")),
        label(width - 132, height - 48, 118, 34, "$INFO[ListItem.Property(length)]", "font_flag", TEXT,
              "<align>center</align><aligny>center</aligny>"),
        '<control type="progress"><left>16</left><top>%d</top><width>%d</width><height>6</height>'
        '<texturebg colordiffuse="66FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%s">kodeck-white.png</midtexture>'
        '<info>ListItem.PercentPlayed</info>%s</control>'
        % (height - 14, width - 32, ACCENT, visible("Integer.IsGreater(ListItem.PercentPlayed,0)")),
    ]
    if focused:
        parts.append('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
                     '<texture colordiffuse="%s">kodeck-ring-%s.png</texture>%s</control>'
                     % (-L.RING, -L.RING, width + 2 * L.RING, height + 2 * L.RING, ACCENT, name,
                        visible("Control.HasFocus(%d)" % container)))
    parts += title_labels(0, height + 10, width, "", focused, container)
    parts.append(label(0, height + 44, width, 30, "$INFO[ListItem.Label2]", "font10", MUTED))
    return "\n".join(parts)


def recordings(control_id, kind, left, top, width, height, item, tile_size, name, extra):
    layouts = []
    for focused in (False, True):
        tag = "focusedlayout" if focused else "itemlayout"
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>'
                       % (tag, item[0], item[1], tile(tile_size[0], tile_size[1], name, focused, control_id), tag))
    return ('<control type="%s" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<onleft>%d</onleft><scrolltime tween="cubic" easing="out">220</scrolltime>%s\n%s\n</control>'
            % (kind, control_id, left, top, width, height, L.SIDEBAR_LIST, extra, "\n".join(layouts)))


def home():
    rows = []
    width = 1920 - L.CONTENT_X
    for group, header, row in zip(L.ROW_GROUPS, L.ROW_HEADERS, L.ROW_LISTS):
        # the window places each group (rows without entries are left out)
        rows.append(
            '<control type="group" id="%d"><left>%d</left><top>0</top>%s\n%s\n%s\n</control>' % (
                group, L.CONTENT_X,
                visible("String.IsEqual(%s,home) + Integer.IsGreater(Container(%d).NumItems,0)" % (PAGE, row)),
                label(0, 0, width - 60, L.ROW_HEADER, "", "font30_title", TEXT, control_id=header),
                recordings(row, "list", 0, L.ROW_HEADER, width, L.ROW_TILE[1] + L.ROW_TEXT,
                           (L.ROW_ITEM_WIDTH, L.ROW_TILE[1] + L.ROW_TEXT), L.ROW_TILE, "row",
                           "<orientation>horizontal</orientation>")))
    return "\n".join(rows)


def grid_pages():
    width = 1920 - L.CONTENT_X
    grid_visible = "!String.IsEqual(%s,home) + !String.IsEqual(%s,channels)" % (PAGE, PAGE)
    return "\n".join([
        label(L.CONTENT_X, 44, width - 60, 64, "$INFO[Window.Property(kodeck.title)]", "font45_title", TEXT,
              visible("!String.IsEqual(%s,home)" % PAGE), L.TITLE),
        recordings(L.GRID, "panel", L.CONTENT_X, L.GRID_TOP, width, 1080 - L.GRID_TOP, L.GRID_ITEM, L.GRID_TILE, "grid",
                   "<orientation>vertical</orientation>" + visible(grid_visible)),
        channels(),
        label(L.CONTENT_X, 420, width - 160, 120, "$INFO[Window.Property(kodeck.empty)]", "font13", MUTED,
              "<align>center</align><wrapmultiline>true</wrapmultiline>"
              + visible("!String.IsEmpty(Window.Property(kodeck.empty))"), L.EMPTY),
    ])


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
                         '<texture colordiffuse="%s">kodeck-ring-channel.png</texture>%s</control>'
                         % (left - L.RING, 10 - L.RING, size + 2 * L.RING, size + 2 * L.RING, ACCENT,
                            visible("Control.HasFocus(%d)" % L.CHANNELS)))
        layouts.append('<%s width="%d" height="%d">\n%s\n</%s>' % (tag, L.CHANNEL_ITEM[0], L.CHANNEL_ITEM[1],
                                                               "\n".join(parts), tag))
    return ('<control type="panel" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<onleft>%d</onleft><orientation>vertical</orientation><scrolltime tween="cubic" easing="out">220</scrolltime>'
            '%s\n%s\n</control>' % (L.CHANNELS, L.CONTENT_X, L.GRID_TOP, 1920 - L.CONTENT_X, 1080 - L.GRID_TOP,
                                    L.SIDEBAR_LIST, visible("String.IsEqual(%s,channels)" % PAGE), "\n".join(layouts)))


def sheet_clip(control_id, frame, ring, ring_texture, extra):
    """A clip the size of one frame (and the ring around it), holding one item: its sheet (the item's art) drawn ten
    frames wide and high, placed so the frame in the item's property cell (row * 10 + column) sits under the clip.
    One layout per cell: Kodi draws nothing of an image a slide animation moves inside a list's layout, nor reads
    Window.Property in one, so the code gives the clip a new item for every frame. The sheet is a local file (see
    kodeck/sheets.py), loaded as it is drawn: in the background, the clip would be empty for a moment."""
    w, h = frame
    size = (w + 2 * ring, h + 2 * ring)
    overlay = ""
    if ring_texture:
        overlay = ('<control type="image"><left>0</left><top>0</top><width>%d</width><height>%d</height>'
                   '<texture colordiffuse="%s">%s</texture></control>' % (size[0], size[1], ACCENT, ring_texture))
    layouts = []
    for cell in range(L.SHEET * L.SHEET):
        row, column = divmod(cell, L.SHEET)
        content = ('<control type="image"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
                   '<texture>$INFO[ListItem.Art(thumb)]</texture></control>%s'
                   % (ring - column * w, ring - row * h, w * L.SHEET, h * L.SHEET, overlay))
        for tag in ("itemlayout", "focusedlayout"):
            layouts.append('<%s width="%d" height="%d" condition="String.IsEqual(ListItem.Property(cell),%d)">%s</%s>'
                           % (tag, size[0], size[1], cell, content, tag))
    return ('<control type="list" id="%d"><left>0</left><top>0</top><width>%d</width><height>%d</height>%s\n%s\n</control>'
            % (control_id, size[0], size[1], extra, "\n".join(layouts)))


def preview(control_id, tile_size, name):
    """A focused tile's preview, the ring around it covering the sheet's edges."""
    return sheet_clip(control_id, tile_size, L.RING, "kodeck-ring-%s.png" % name,
                      visible("String.IsEqual(Window.Property(kodeck.preview),%d)" % control_id))


def sidebar():
    is_page = "String.IsEqual(Window.Property(kodeck.nav),ListItem.Property(page))"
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
</controls>
</window>
""" % (L.SIDEBAR_LIST, image(0, 0, 1920, 1080, "kodeck-white.png", BACKGROUND), home(), grid_pages(),
       preview(L.PREVIEW_ROW, L.ROW_TILE, "row"), preview(L.PREVIEW_GRID, L.GRID_TILE, "grid"), sidebar())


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
            (60, 420, ""), (61, 340, visible("!String.IsEmpty(Window.Property(kodeck.button61))"))))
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
<control type="image"><left>120</left><top>150</top><width>64</width><height>64</height><aspectratio>scale</aspectratio>
<texture diffuse="kodeck-mask-channel.png" background="true">$INFO[Window.Property(kodeck.avatar)]</texture></control>
%(channel)s
%(live)s
%(live_label)s
<control type="textbox"><left>120</left><top>240</top><width>1080</width><height>140</height><font>font45_title</font>
<textcolor>%(text)s</textcolor><label>$INFO[Window.Property(kodeck.title)]</label></control>
%(meta)s
<control type="textbox"><left>120</left><top>450</top><width>1000</width><height>110</height><font>font12</font>
<textcolor>%(muted)s</textcolor><label>$INFO[Window.Property(kodeck.plot)]</label></control>
<control type="progress" id="80"><left>120</left><top>586</top><width>480</width><height>6</height>
<texturebg colordiffuse="44FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%(accent)s">kodeck-white.png</midtexture>
<visible>!String.IsEmpty(Window.Property(kodeck.percent))</visible></control>
<control type="grouplist" id="50"><left>120</left><top>620</top><width>1200</width><height>80</height>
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
</controls>
</window>
""" % {
        "background": image(0, 0, 1920, 1080, "kodeck-white.png", BACKGROUND),
        "fade": image(560, 0, 1360, 765, "kodeck-fade.png"),
        "channel": label(204, 150, 900, 64, "$INFO[Window.Property(kodeck.channel)]", "font13", TEXT,
                         "<aligny>center</aligny>"),
        "live": '<control type="image"><left>120</left><top>96</top><width>86</width><height>34</height>'
                '<texture border="17" colordiffuse="%s">kodeck-pill.png</texture>%s</control>'
                % (LIVE, visible("String.IsEqual(Window.Property(kodeck.live),true)")),
        "live_label": label(120, 96, 86, 34, s(30400), "font_flag", TEXT, "<align>center</align><aligny>center</aligny>"
                            + visible("String.IsEqual(Window.Property(kodeck.live),true)")),
        "meta": label(120, 396, 1200, 40, "$INFO[Window.Property(kodeck.meta)]", "font13", MUTED),
        "buttons": buttons,
        "chapters_label": label(120, 746, 600, 44, s(30034), "font25_title", TEXT,
                                visible("Integer.IsGreater(Container(70).NumItems,0)")),
        "chapter": chapter,
        "text": TEXT, "muted": MUTED, "accent": ACCENT,
    }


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

    line = label(0, 0, cw - 44, L.CHAT_LINE, "$INFO[ListItem.Label]", "font10", TEXT, "<aligny>center</aligny>")
    chat_layouts = ['<%s width="%d" height="%d">%s</%s>' % (tag, cw - 40, L.CHAT_LINE, line, tag)
                    for tag in ("itemlayout", "focusedlayout")]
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
        # as many lines as the window gives it, so it never scrolls: the newest at the bottom
        '<control type="list" id="%d"><left>20</left><top>%d</top><width>%d</width><height>%d</height>'
        '<orientation>vertical</orientation><scrolltime>0</scrolltime>\n%s\n</control>'
        % (L.OSD_CHAT, L.CHAT_TOP, cw - 40, frame.chat_lines * L.CHAT_LINE, "\n".join(chat_layouts)),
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
    count = len([b for b in osd_buttons() if not (theater and b == "chat")])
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
        '<control type="image"><left>%d</left><top>56</top><width>64</width><height>64</height>'
        '<aspectratio>scale</aspectratio><texture diffuse="kodeck-mask-channel.png" background="true">$INFO[%s]'
        '</texture></control>' % (frame.x, prop("kodeck.avatar")),
        label(frame.x + 84, 56, 900, 64, "$INFO[%s]" % prop("kodeck.channel"), "font13", TEXT,
              "<aligny>center</aligny>"),
        label(frame.x, 136, frame.width - 360, 60, "$INFO[%s]" % prop("kodeck.title"), "font30_title", TEXT),
        label(frame.x, 200, frame.width - 360, 40, "$INFO[%s]" % prop("kodeck.chapter"), "font13", ACCENT),
        label(frame.x, 244, frame.width - 200, 36, "$INFO[%s]$INFO[%s, · ]" % (prop("kodeck.meta"), prop("kodeck.stats")),
              "font12", MUTED),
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

    knob = L.OSD_KNOB_SIZE
    controls = [
        # the video itself, in place of Kodi's fullscreen video
        image(0, 0, 1920, 1080, "kodeck-white.png", "FF000000"),
        '<control type="videowindow"><left>%d</left><top>%d</top><width>%d</width><height>%d</height></control>'
        % frame.video,
        chat,
        '<control type="group">',
        '<animation effect="fade" start="100" end="0" time="250" condition="!%s">Conditional</animation>' % shown,
        *status,
        # the timeline: Kodi's progress under the picture of the chat's activity and the markers
        image(frame.x, frame.track_y, frame.width, L.OSD_TRACK, "kodeck-white.png", "40FFFFFF"),
        '<control type="progress" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texturebg colordiffuse="00FFFFFF">kodeck-white.png</texturebg><midtexture colordiffuse="%s">kodeck-white.png'
        '</midtexture></control>' % (L.OSD_PROGRESS, frame.x, frame.track_y, frame.width, L.OSD_TRACK, ACCENT),
        '<control type="image" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texture></texture></control>' % (L.OSD_TIMELINE, frame.x, frame.timeline_y, frame.width, timeline_height),
        '<control type="image" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texture colordiffuse="%s">kodeck-dot.png</texture>%s</control>'
        % (L.OSD_KNOB_RING, frame.x - L.OSD_KNOB_RING_SIZE // 2, frame.track_y + (L.OSD_TRACK - L.OSD_KNOB_RING_SIZE) // 2,
           L.OSD_KNOB_RING_SIZE, L.OSD_KNOB_RING_SIZE, ACCENT,
           visible("Control.HasFocus(%d) + !%s" % (L.OSD_SEEKBAR, seeking))),
        '<control type="image" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texture colordiffuse="%s">kodeck-dot.png</texture></control>'
        % (L.OSD_KNOB, frame.x - knob // 2, frame.track_y + (L.OSD_TRACK - knob) // 2, knob, knob, TEXT),
        # the track has focus through this button over it
        '<control type="button" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
        '<texturefocus></texturefocus><texturenofocus></texturenofocus><label></label><ondown>%d</ondown></control>'
        % (L.OSD_SEEKBAR, frame.x, frame.timeline_y, frame.width, timeline_height, L.OSD_BUTTONS),
        label(frame.x, frame.times_y, 400, 36, "$INFO[%s]" % prop("kodeck.position"), "font12", TEXT),
        label(frame.x + frame.width - 400, frame.times_y, 400, 36, "$INFO[%s]" % prop("kodeck.remaining"), "font12",
              MUTED, "<align>right</align>"),
        # where a seek goes, and its frame
        '<control type="image" id="%d"><left>0</left><top>%d</top><width>4</width><height>%d</height>'
        '<texture colordiffuse="%s">kodeck-white.png</texture>%s</control>'
        % (L.OSD_CURSOR, frame.timeline_y - 8, timeline_height + 8, TEXT, visible(seeking)),
        '<control type="group" id="%d"><left>0</left><top>%d</top>%s' % (L.OSD_PREVIEW_GROUP, frame.preview_y,
                                                                        visible(seeking)),
        '<control type="image"><left>-4</left><top>-4</top><width>%d</width><height>%d</height>'
        '<texture border="20" colordiffuse="FF000000">kodeck-pill.png</texture></control>'
        % (L.OSD_PREVIEW[0] + 8, L.OSD_PREVIEW[1] + 92),
        sheet_clip(L.OSD_PREVIEW_CLIP, L.OSD_PREVIEW, 0, None,
                   visible("String.IsEqual(%s,1)" % prop("kodeck.previewready"))),
        label(0, L.OSD_PREVIEW[1] + 8, L.OSD_PREVIEW[0], 40, "$INFO[%s]" % prop("kodeck.seektime"), "font13", TEXT,
              "<align>center</align>"),
        label(0, L.OSD_PREVIEW[1] + 46, L.OSD_PREVIEW[0], 30, "$INFO[%s]" % prop("kodeck.seekchapter"), "font10", MUTED,
              "<align>center</align>"),
        '</control>',
        buttons,
        button_name,
        '</control>',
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


def osd_buttons():
    """The player's buttons, by name, as kodeck/osd.py lists them (read from there, as it imports Kodi)."""
    import re
    source = (PLUGIN / "resources" / "lib" / "kodeck" / "osd.py").read_text(encoding="utf-8")
    block = source[source.index("BUTTONS = ("):source.index(")\n\n\n", source.index("BUTTONS = ("))]
    return re.findall(r'\("(\w+)", \d+\)', block)


if __name__ == "__main__":
    out = PLUGIN / "resources" / "skins" / "default" / "1080i"
    (out / "script-kodeck-main.xml").write_text(main_window(), encoding="utf-8", newline="\n")
    (out / "script-kodeck-detail.xml").write_text(detail_window(), encoding="utf-8", newline="\n")
    (out / "script-kodeck-osd.xml").write_text(osd_window(False), encoding="utf-8", newline="\n")
    (out / "script-kodeck-theater.xml").write_text(osd_window(True), encoding="utf-8", newline="\n")
