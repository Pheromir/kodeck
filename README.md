# Kodeck

Kodeck is a Kodi add-on for [Tapedeck](https://github.com/ferrichrome/tapedeck), a server that records live streams from Twitch, YouTube, Kick and, with extensions, other services. It plays what Tapedeck recorded on a TV, for example with LibreELEC.

- Kodeck has a window of its own, with the pages of Tapedeck's web app in a sidebar.
- **Home** shows what is recording now, what you were watching and what is new. Running recordings update by themselves.
- A tile you stay on shows stills from its recording.
- Every recording and channel has the mark of its service in a corner, those of extensions too.
- Each recording has a page with its summary and chapters, to resume it, start it over or mark it as watched.
- **Kodeck's player** has chat activity, chapters, highlights and bookmarks on its timeline, and a preview while you seek.
- The chat runs along with its badges and emotes (Twitch, YouTube, Kick, 7TV, BetterTTV and FrankerFaceZ), over the video or beside it in **theater mode**.
- Running recordings can be paused and gone back in. When a stream breaks off, playback waits and goes on by itself.
- Where you stop is saved in Tapedeck, so you can go on in the browser.
- Transcripts play as subtitles.
- **OK** opens a recording or the player's controls, **Play** starts a tile right away, **Left** and **Right** jump 10 s, **Home** ends Kodeck.

## Screenshots

All channels, games, titles and chats in these pictures are made up. Click one to see it in full size.

<a href="docs/screenshots/home.webp"><img src="docs/screenshots/home.webp" alt="Kodeck's home page"></a>

Home: what is recording now, what you were watching and what is new.

<table>
<tr>
<td width="50%" valign="top"><a href="docs/screenshots/recording.webp"><img src="docs/screenshots/recording.webp" alt="A recording's page"></a><br>A recording's page, with its summary and chapters. It resumes where you stopped.</td>
<td width="50%" valign="top"><a href="docs/screenshots/player.webp"><img src="docs/screenshots/player.webp" alt="The player while seeking"></a><br>The player while seeking: chat activity, chapters and highlights on the timeline, and a preview of the place.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/screenshots/theater.webp"><img src="docs/screenshots/theater.webp" alt="Theater mode"></a><br>Theater mode: the chat has a column of its own beside the video.</td>
<td width="50%" valign="top"><a href="docs/screenshots/library.webp"><img src="docs/screenshots/library.webp" alt="The library"></a><br>The library: every recording, newest first.</td>
</tr>
</table>

<table>
<tr>
<td width="33%" valign="top"><a href="docs/screenshots/channels.webp"><img src="docs/screenshots/channels.webp" alt="The channels"></a><br>The channels, each with its recordings.</td>
<td width="33%" valign="top"><a href="docs/screenshots/moments.webp"><img src="docs/screenshots/moments.webp" alt="Chapters and moments"></a><br>Chapters, highlights and bookmarks to jump to.</td>
<td width="33%" valign="top"><a href="docs/screenshots/search.webp"><img src="docs/screenshots/search.webp" alt="The search"></a><br>The search, typed on screen, on a keyboard or on a phone.</td>
</tr>
</table>

## What you need

- Tapedeck 0.2.0 or newer, with an admin password set. Without one, Kodi needs no linking, but Tapedeck answers only on local addresses and `ALLOWED_HOSTS`.
- Kodi 20 Nexus or newer (LibreELEC 11 and later). Running recordings play through *InputStream Adaptive*: they start where they are now, can be paused and gone back in, and keep growing. Where it is missing (LibreELEC doesn't bring it), Kodi offers to install it from its repository the first time one plays; one that is off is turned on. Without it Kodi's own player plays them live only.

## Install

With the repository, Kodi keeps Kodeck up to date:

1. Download [repository.kodeck-1.0.1.zip](https://pheromir.github.io/kodeck/repository.kodeck-1.0.1.zip) and copy it to the Kodi device, or add `https://pheromir.github.io/kodeck/` as a file source in Kodi's file manager.
2. **Settings → Add-ons → Install from zip file**, and pick the ZIP. Allow unknown sources if Kodi asks.
3. **Install from repository → Kodeck Repository → Video add-ons → Kodeck**.

Without updates, install `plugin.video.kodeck-<version>.zip` from the [release page](https://pheromir.github.io/kodeck/) the same way.

## Link Kodi

1. Open Kodeck and enter Tapedeck's address, such as `http://nas:8080`.
2. Kodi shows a code, the address of Tapedeck's `/link` page, and a QR code.
3. On a phone or computer where you are logged in to Tapedeck, open the page (or scan the QR code) and confirm the code. Kodi gets the role of whoever confirms it; an admin may pick viewer.

Kodi then sends its own token with every request. To sign it out, remove it in Tapedeck under **Settings → Login and access → Devices**. Kodeck then asks to link again. **Unlink this device** in the add-on's settings forgets the token on the Kodi side.

## Settings

**Settings** in Kodeck's sidebar opens its own settings page, in Kodeck's language: a switch flips with OK, a choice opens a dropdown at its row, the address opens Kodeck's on-screen keyboard (as does the search), linking and unlinking run from there. Kodi's own settings dialog (the add-on's context menu) shows the same settings, in Kodi's language.

The on-screen keyboard has its letters where the keyboards of that language have them, and capitals and signs on a key of their own. A real keyboard, or a remote app on a phone, types into its text field, where **Enter** is done; **OK** of a remote there opens Kodi's own keyboard. It opens where text was typed the last time: on the keys or in the field.

| Setting | |
|---|---|
| Language | Kodeck's texts in English or German, or in Kodi's language (English where Kodeck has none for it) |
| Tapedeck address | Where Kodi reaches Tapedeck |
| Check the TLS certificate | Off only for a server with a self-signed certificate |
| Recordings per page | 25 to 200 |
| Kodi's list view | Plain Kodi lists instead of Kodeck's window |
| Save where I stop watching | Sends the position every 30 s and when playback stops |
| Kodeck's player | Kodeck's own controls while a recording plays; off: Kodi's player as the skin draws it |
| Show the chat while playing | The chat over the video at the right; the player's Chat button switches it too |
| Emotes in the chat | All; only Twitch's, YouTube's and Kick's own; or none, the chat as text with Kodeck's own badges (the lightest for a weak device) |
| Animated emotes | Off: they stand still, which is lighter for a weak device |
| Theater mode | The video at the left and the chat in a column of its own; the player's Theater mode button switches it too |
| Seek further when pressed in a row | Presses close together on the timeline move 10 s, then 30 s, 1 min and 5 min; off: always 10 s |

## Security

- The device's token is kept in the add-on's settings, as Kodi keeps all settings: in plain text in its profile. Remove the device in Tapedeck to end it.
- Kodeck notes which server gave the token. With another address in the settings the token isn't sent: that server gets a link of its own.
- Thumbnails and channels' pictures are fetched by Kodeck and handed to Kodi as local files (`kodeck/pictures` in Kodi's temp folder, for 30 days after their last use): Kodi keeps every picture's address in its database and gives it out through its remote interface. A channel's picture comes from its platform's servers (Twitch's, YouTube's, Kick's …), which see this device's address, unless one was set in Tapedeck. Versions before 0.3.24 gave it addresses with the token in them. Kodeck takes those out of Kodi's cache as Kodi starts; to end a token that was in them, remove the device in Tapedeck and link it again.
- Kodi doesn't get to see the token, as it writes the address of what it plays into its log once that is to tell everything: Kodeck's service on the device fetches the video from Tapedeck, with the token, and passes it on to Kodi. While that service doesn't run nothing plays, and Kodeck says so.
- The token is sent to Tapedeck's host and port only, not to others a redirect leads to, nor from https to http. With **Check the TLS certificate** off, nothing proves that host is Tapedeck.
- The service answers on 127.0.0.1 only, and passes on nothing but recordings' files, each under a key of its own that holds until Kodi ends. The secret the keys are made with is in a file beside the add-on's settings, not where Kodi's remote interface could tell it. That may tell the address of what plays: it opens this recording only.
- Of what answers at Tapedeck's address no more than 32 MB is taken at a time, also once it is unpacked: something else there can't fill the device's memory.
- The repository gives a SHA-256 hash for each ZIP, which Kodi checks after downloading.
- Emotes and badges in the chat come from Twitch's, YouTube's and Kick's servers and, with **Emotes in the chat** on *All*, from 7TV, BetterTTV and FrankerFaceZ, each for the platforms it is made for and none for an extension's channels: they see this device's address and which channel's recording plays, nothing of Tapedeck. Nobody else is asked for one, whatever address a message or a list names, and all of them over https only. What was fetched is kept in Kodi's temp folder (`kodeck/emotes`), so they are asked only for what this device hasn't got: a picture once, a channel's lists every 6 hours; what wasn't used for 30 days goes. *None* asks none of them.

## Development

Plain Python 3 without dependencies; `segno` (BSD-3) is included for the QR code. GitHub runs the tests with every push, checks the code with [ruff](https://docs.astral.sh/ruff/) (`ruff.toml` says for what), and that the XML is what `make_skin.py` writes.

```sh
python -m unittest discover -s tests -t .   # tests, with stand-ins for Kodi's modules and Tapedeck
ruff check                                  # names that don't exist, what isn't used, and the usual slips
python tools/build.py                       # dist/: both ZIPs with their .sha256, addons.xml and its .md5, index.html
python tools/make_art.py                    # icon, fanart, the window's textures and icons (needs Pillow)
python tools/make_skin.py                   # the windows' and dialogs' XML, from kodeck/layout.py
```

`plugin.video.kodeck/` is the add-on: `default.py` opens the window (or the lists), `service.py` saves the position and opens Kodeck's player over the video. The code is in `resources/lib/kodeck/`: `api.py` talks to Tapedeck, `device.py` links the device (RFC 8628), `items.py` turns Tapedeck's answers into tiles and list entries, `files.py` writes and tidies what is kept on disk, `pictures.py` fetches recordings' and channels' pictures to it, `public.py` asks others than Tapedeck (the emotes' services, the platforms), without the token, `services.py` keeps what Tapedeck says of its services (an extension's name, its words for why a stream can't be recorded), `marks.py` draws their marks, which Tapedeck has as SVG paths and Kodi can't show, `png.py` writes PNGs, `connections.py` keeps connections to Tapedeck open between requests, `steady.py` reads a file of Tapedeck's on where an answer breaks off, `heads.py` fetches the beginnings of saved recordings ahead, so that they start sooner (`kodeck/heads` in Kodi's temp folder keeps the last four for 30 days, while the disk has 2 GB to spare), `layout.py` holds the window's sizes; `fonts.py` reads a font file (which characters it has, how high its lines are); `timeline.py` holds what the player shows (times in the video, the timeline picture as a PNG, the chat), `worker.py` runs what asks Tapedeck off the threads that draw, `stills.py` the grey frame over a running recording that waits for its stream, `entry.py` the on-screen keyboard's keys, `emotes.py` the chat's emotes and badges (the services' lists, a message's pieces, their pictures), `chatlines.py` a message's lines with blanks where its emotes go, measured in the skin's font, `localserver.py` what the service serves to Kodi, at the addresses of `addresses.py`: saved recordings, and running ones' segments and playlists (InputStream Adaptive starts Tapedeck's at its last part and fails seeking across its parts: the live form leaves the parts' boundaries out, a snapshot with an end reaches the earlier parts); these don't import Kodi. `gui.py` (the window) with `running.py` (running recordings' tiles), `previews.py` (the focused tile's stills) and `settings_view.py` (its settings page), `detail.py`, `osd.py` (the player's windows, which `session.py` opens for the service in place of Kodi's fullscreen video) with `seeking.py` (jumps and the seek bar), `live.py` (a running recording's own steps) and `chatview.py` (the chat's labels and emote pictures in a group that moves up as lines come, so that a new line touches only its own), `sheets.py`, `playback.py`, `pickers.py` (Kodeck's boxes in place of Kodi's dialogs), `link.py`, `router.py` and `progress.py` are the Kodi side. The windows' XML is written by `tools/make_skin.py`. Previews (a focused tile's stills, the frame over the seek bar) are frames `sheets.py` cuts out of Tapedeck's preview sheets with Pillow, which Kodi brings: Kodi can't show part of a picture, and a list's item layouts, chosen once rather than per item, can't place a sheet under a clip.

To release, raise `version` in `plugin.video.kodeck/addon.xml` and add a line to `<news>`. Then run `tools/build.py` and publish `dist/` on the `gh-pages` branch.

## License

MIT, see [LICENSE](LICENSE). `segno` is BSD-3-Clause, see `plugin.video.kodeck/resources/lib/segno/LICENSE`.
