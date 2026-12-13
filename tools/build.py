"""Builds the add-ons' ZIPs and the Kodi repository that serves them, in dist/ (what GitHub Pages publishes)."""

import hashlib
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDONS = ["plugin.video.kodeck", "repository.kodeck"]
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".pyi"}
FIXED_TIME = (2026, 1, 1, 0, 0, 0)  # the same files make the same ZIP

# Kodi reads these pages like a server's folder listing: it keeps only links whose text is their address. Once it
# has listed a folder, it takes a file missing from that list for one that doesn't exist, without asking the server:
# so every page lists all of its folder, or the repository's checksum and index can't be read after browsing here.
INTRO = """<h1>Kodeck</h1>
<p>Tapedeck for Kodi. Add this address as a source in Kodi's file manager and install {repo} from a ZIP file,
then Kodeck from the Kodeck Repository. {plugin} installs the add-on without updates.</p>
"""
PAGE = """<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<title>Kodeck</title>
{intro}<table>
{rows}
</table>
</html>
"""
UNLISTED = {"index.html", ".nojekyll"}


def addon_info(folder):
    root = ET.parse(folder / "addon.xml").getroot()
    return root.get("id"), root.get("version")


def files_of(folder):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not SKIP_DIRS & set(path.parts) and path.suffix not in SKIP_SUFFIXES:
            yield path


def zip_addon(folder, target):
    addon_id = folder.name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files_of(folder):
            info = zipfile.ZipInfo("%s/%s" % (addon_id, path.relative_to(folder).as_posix()), FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())


def addons_xml(folders):
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<addons>"]
    for folder in folders:
        text = (folder / "addon.xml").read_text(encoding="utf-8")
        parts.append(text[text.index("<addon "):].rstrip())
    parts.append("</addons>")
    return "\n".join(parts) + "\n"


def build(dist):
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True)
    folders = [ROOT / name for name in ADDONS]
    zips = {}
    for folder in folders:
        addon_id, version = addon_info(folder)
        if addon_id != folder.name:
            raise SystemExit("%s/addon.xml names %s" % (folder.name, addon_id))
        out = dist / addon_id
        out.mkdir()
        target = out / ("%s-%s.zip" % (addon_id, version))
        zip_addon(folder, target)
        # Kodi checks an add-on it downloads against this (the repository's <hashes>sha256</hashes>): the text up to
        # the first blank is the hash
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        target.with_name(target.name + ".sha256").write_text("%s  %s\n" % (digest, target.name), encoding="ascii",
                                                             newline="\n")
        for asset in ("icon.png", "fanart.jpg"):
            if (folder / asset).exists():
                shutil.copy2(folder / asset, out / asset)
        zips[addon_id] = target.relative_to(dist).as_posix()
    index = addons_xml(folders)
    (dist / "addons.xml").write_text(index, encoding="utf-8", newline="\n")
    (dist / "addons.xml.md5").write_text(hashlib.md5(index.encode("utf-8")).hexdigest(), encoding="ascii")
    (dist / ".nojekyll").write_text("")
    for path in zips.values():
        shutil.copy2(dist / path, dist / Path(path).name)
    intro = INTRO.format(repo=Path(zips["repository.kodeck"]).name, plugin=Path(zips["plugin.video.kodeck"]).name)
    write_listings(dist, intro)
    return zips


def write_listings(dist, intro):
    for folder in [dist] + sorted(p for p in dist.rglob("*") if p.is_dir()):
        entries = sorted(p.name + "/" for p in folder.iterdir() if p.is_dir())
        entries += sorted(p.name for p in folder.iterdir() if p.is_file() and p.name not in UNLISTED)
        rows = "\n".join('<tr><td><a href="%s">%s</a></td></tr>' % (name, name) for name in entries)
        page = PAGE.format(intro=intro if folder == dist else "", rows=rows)
        (folder / "index.html").write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    for path in build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist").values():
        print(path)
