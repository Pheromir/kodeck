# Kodeck

Kodeck is a Kodi add-on for Tapedeck, a server that records Twitch, YouTube, Kick and Chaturbate live streams. It plays what Tapedeck recorded on a TV, for example with LibreELEC.

> Tapedeck itself is a private project for now, so this add-on is only of use to those who run it.

- A window of its own: a sidebar with **Home**, then the pages as Tapedeck's web app names them: **Now**, **Continue watching**, **Library** (newest first, loading more as you scroll), **Starred**, **Channels**, **Search** and **Settings**. Home has rows of tiles for what is recording now, what you were watching and what is new.
- A running recording's tile shows what Tapedeck's web app shows in place of its LIVE badge: *Reconnecting* with the time left until it is saved, *Private show* and the like for a Chaturbate room that isn't public, *Paused* or *Pausing* for a word in its title, the recording limit or a full disk. Its countdown runs; every 30 s the running recordings' states and latest pictures are asked for again, and recordings that started or ended join or leave Home's first row and the Now page, without the page built anew or the focus moved; Home's other rows take in what was saved meanwhile. After the device slept, the page shown is loaded again.
- Kodi's **Home** key ends Kodeck. A page that takes a while says so, and so does one that can't be loaded.
- A tile you stay on runs through stills from the whole recording, once Tapedeck has made its preview sheets.
- **OK** opens a recording's page: its picture, channel, date, length, resolution and summary, *Resume from …* or *Play*, *From the beginning*, *Mark as watched* unless it is, *Mark as unwatched* once started (a recording in Continue watching has both; either takes it out of there, and a viewer's role is enough), and its chapters to start from. The remote's **Play** key plays a tile right away, from where you stopped.
- Saved recordings play from their MP4, so you can seek, and their chapters are shown. Such a file begins with its index, tens of megabytes for a recording of many hours, which Kodi reads whole before it shows a picture: Kodeck fetches it as soon as a recording's page opens, and keeps those of the last four recordings in Kodi's temp folder (`kodeck/heads`, while the disk has 2 GB to spare), for 30 days after their last use. Where Tapedeck's answer breaks off in the middle (Wi-Fi, a proxy in front of it), Kodeck's service asks for the rest and notes it in Kodi's log, so that playback goes on. Transcripts play as subtitles.
- **Kodeck's player**: the channel, the stream's title and chapter, viewers and chat messages a minute at that point, and a timeline with the chat's activity, its highlights, chapters, bookmarks and paid messages. **Left/Right** jump 10 s, pressed in a row another 10 s each; with the controls open (**OK**), they move a cursor on the timeline with a preview frame, and **OK** goes there. The buttons below go to the previous or next chapter, the next highlight or any chapter, highlight or bookmark, set a bookmark, turn the chat and subtitles on and off, switch theater mode, open Kodi's own video, audio and subtitle settings (scaling, deinterlacing, view mode …) and stop. **Back** closes the controls, and then playback; **Home** stops it too. A running recording has a **Go live** button, and its LIVE badge is red while it plays where the recording is now. When its stream breaks off and Tapedeck waits for it to come back, playback pauses before the end of what was recorded: over the frame it stopped at, in grey, *Stream interrupted* stays with Tapedeck's state of the recording (*Reconnecting* with its countdown, *Private show* …), read again every 10 s, until there is more and playback goes on by itself. The chat runs beside the video as it was written, each author with their badges as icons (host, moderator, VIP, subscriber or member, verified), and its emotes as pictures, as Tapedeck shows them: Twitch's, YouTube's and Kick's own, and those the channel has on 7TV, BetterTTV and FrankerFaceZ, animated ones moving (Kodi plays GIFs, which those services offer); **theater mode** gives it a column of its own beside the video, as in Tapedeck, so that nothing covers the picture. A recording without a chat (Chaturbate's, for one) has neither. The controls show only when wanted, in both.
- Where you stop watching is saved in Tapedeck, and the browser shows it under Continue watching.
- Messages, questions, lists to choose from and short notes are Kodeck's own boxes. Kodi's show only where Kodi brings them itself: its video, audio and subtitle settings, installing InputStream Adaptive, the volume, the moment a video takes to start, and in Kodi's list view.
- **Kodi's list view** in the settings shows the same as plain Kodi lists instead, for skins and widgets.
- Titles, names and chat are drawn in the skin's own fonts, as everything in Kodi is. What those lack (emoji, mostly) Kodi would draw as empty boxes: Kodeck reads the skin's font and leaves such characters out, and shows letters, digits and signs in a decorative shape (𝓐, 🅰, ➊, ❗) as ordinary ones.

## What you need

- Tapedeck 0.1.9rc9 or newer, with an admin password set. Without one, Kodi needs no linking, but Tapedeck answers only on local addresses and `ALLOWED_HOSTS`.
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
| Emotes in the chat | All; only Twitch's, YouTube's and Kick's own; or none, the chat as text only (the lightest for a weak device) |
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
- Emotes in the chat come from Twitch's, YouTube's and Kick's servers and, with **Emotes in the chat** on *All*, from 7TV, BetterTTV and FrankerFaceZ: they see this device's address and which channel's recording plays, nothing of Tapedeck. Nobody else is asked for one, whatever address a message or a list names, and all of them over https only. What was fetched is kept in Kodi's temp folder (`kodeck/emotes`), so they are asked only for what this device hasn't got: a picture once, a channel's lists every 6 hours; what wasn't used for 30 days goes. *None* asks none of them.

## Development

Plain Python 3 without dependencies; `segno` (BSD-3) is included for the QR code. GitHub runs the tests with every push, checks the code with [ruff](https://docs.astral.sh/ruff/) (`ruff.toml` says for what), and that the XML is what `make_skin.py` writes.

```sh
python -m unittest discover -s tests -t .   # tests, with stand-ins for Kodi's modules and Tapedeck
ruff check                                  # names that don't exist, what isn't used, and the usual slips
python tools/build.py                       # dist/: both ZIPs with their .sha256, addons.xml and its .md5, index.html
python tools/make_art.py                    # icon, fanart, the window's textures and icons (needs Pillow)
python tools/make_skin.py                   # the windows' and dialogs' XML, from kodeck/layout.py
```

`plugin.video.kodeck/` is the add-on: `default.py` opens the window (or the lists), `service.py` saves the position and opens Kodeck's player over the video. The code is in `resources/lib/kodeck/`: `api.py` talks to Tapedeck, `device.py` links the device (RFC 8628), `items.py` turns Tapedeck's answers into tiles and list entries, `files.py` writes and tidies what is kept on disk, `pictures.py` fetches recordings' and channels' pictures to it, `public.py` asks others than Tapedeck (the emotes' services, the platforms), without the token, `png.py` writes PNGs, `connections.py` keeps connections to Tapedeck open between requests, `steady.py` reads a file of Tapedeck's on where an answer breaks off, `heads.py` fetches the beginnings of saved recordings ahead, `layout.py` holds the window's sizes; `fonts.py` reads a font file (which characters it has, how high its lines are); `timeline.py` holds what the player shows (times in the video, the timeline picture as a PNG, the chat), `worker.py` runs what asks Tapedeck off the threads that draw, `stills.py` the grey frame over a running recording that waits for its stream, `entry.py` the on-screen keyboard's keys, `emotes.py` the chat's emotes (the services' lists, a message's pieces, their pictures), `chatlines.py` a message's lines with blanks where its emotes go, measured in the skin's font, `localserver.py` what the service serves to Kodi, at the addresses of `addresses.py`: saved recordings, and running ones' segments and playlists (InputStream Adaptive starts Tapedeck's at its last part and fails seeking across its parts: the live form leaves the parts' boundaries out, a snapshot with an end reaches the earlier parts); these don't import Kodi. `gui.py` (the window) with `running.py` (running recordings' tiles), `previews.py` (the focused tile's stills) and `settings_view.py` (its settings page), `detail.py`, `osd.py` (the player's windows, which `session.py` opens for the service in place of Kodi's fullscreen video) with `seeking.py` (jumps and the seek bar), `live.py` (a running recording's own steps) and `chatview.py` (the chat's labels and emote pictures in a group that moves up as lines come, so that a new line touches only its own), `sheets.py`, `playback.py`, `pickers.py` (Kodeck's boxes in place of Kodi's dialogs), `link.py`, `router.py` and `progress.py` are the Kodi side. The windows' XML is written by `tools/make_skin.py`. Previews (a focused tile's stills, the frame over the seek bar) are frames `sheets.py` cuts out of Tapedeck's preview sheets with Pillow, which Kodi brings: Kodi can't show part of a picture, and a list's item layouts, chosen once rather than per item, can't place a sheet under a clip.

To release, raise `version` in `plugin.video.kodeck/addon.xml` and add a line to `<news>`. Then run `tools/build.py` and publish `dist/` on the `gh-pages` branch.

## License

MIT, see [LICENSE](LICENSE). `segno` is BSD-3-Clause, see `plugin.video.kodeck/resources/lib/segno/LICENSE`.
