# Kodideck

Kodideck is a Kodi add-on for Tapedeck, a server that records Twitch, YouTube, Kick and Chaturbate live streams. It plays what Tapedeck recorded on a TV, for example with LibreELEC.

> Tapedeck itself is a private project for now, so this add-on is only of use to those who run it.

- **Recording now:** streams Tapedeck is recording, played while they run
- **Continue watching**, **Library** (newest first, page by page), **Starred**, **Channels** and **Search**
- Saved recordings play from their MP4, so you can seek, and their chapters are shown. Transcripts play as subtitles.
- Where you stop watching is saved in Tapedeck. Kodi offers to resume from there, and the browser shows it under Continue watching.

## What you need

- Tapedeck 0.1.9rc9 or newer, with an admin password set. Without one, Kodi needs no linking, but Tapedeck answers only on local addresses and `ALLOWED_HOSTS`.
- Kodi 20 Nexus or newer (LibreELEC 11 and later). Running recordings play through *InputStream Adaptive* when it is enabled (LibreELEC ships it), otherwise through Kodi's own player.

## Install

With the repository, Kodi keeps Kodideck up to date:

1. Download [repository.kodideck-1.0.0.zip](https://pheromir.github.io/kodideck/repository.kodideck/repository.kodideck-1.0.0.zip) and copy it to the Kodi device, or add `https://pheromir.github.io/kodideck/` as a file source in Kodi's file manager.
2. **Settings → Add-ons → Install from zip file**, and pick the ZIP. Allow unknown sources if Kodi asks.
3. **Install from repository → Kodideck Repository → Video add-ons → Kodideck**.

Without updates, install `plugin.video.kodideck-<version>.zip` from the [release page](https://pheromir.github.io/kodideck/) the same way.

## Link Kodi

1. Open Kodideck and enter Tapedeck's address, such as `http://nas:8080`.
2. Kodi shows a code, the address of Tapedeck's `/link` page, and a QR code.
3. On a phone or computer where you are logged in to Tapedeck, open the page (or scan the QR code) and confirm the code. Kodi gets the role of whoever confirms it; an admin may pick viewer.

Kodi then sends its own token with every request. To sign it out, remove it in Tapedeck under **Settings → Login and access → Devices**. Kodideck then asks to link again. **Unlink this device** in the add-on's settings forgets the token on the Kodi side.

## Settings

| Setting | |
|---|---|
| Tapedeck address | Where Kodi reaches Tapedeck |
| Check the TLS certificate | Off only for a server with a self-signed certificate |
| Recordings per page | 25 to 200 |
| Save where I stop watching | Sends the position every 30 s and when playback stops |

## Development

Plain Python 3 without dependencies; `segno` (BSD-3) is included for the QR code.

```sh
python -m unittest discover -s tests -t .   # tests, with stand-ins for Kodi's modules and Tapedeck
python tools/build.py                       # dist/: both ZIPs, addons.xml and its .md5, index.html
python tools/make_art.py                    # icon, fanart and the dialog's texture (needs Pillow)
```

`plugin.video.kodideck/` is the add-on: `default.py` lists and plays, `service.py` saves the position. The code is in `resources/lib/kodideck/`: `api.py` talks to Tapedeck, `device.py` links the device (RFC 8628), `items.py` turns Tapedeck's answers into list entries; these three don't import Kodi. `link.py`, `router.py` and `progress.py` are the Kodi side.

To release, raise `version` in `plugin.video.kodideck/addon.xml` and add a line to `<news>`. Then run `tools/build.py` and publish `dist/` on the `gh-pages` branch.

## License

MIT, see [LICENSE](LICENSE). `segno` is BSD-3-Clause, see `plugin.video.kodideck/resources/lib/segno/LICENSE`.
