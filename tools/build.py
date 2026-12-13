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

# Kodi's file manager reads a page like a server's folder listing: it keeps only links whose text is their address,
# so the ZIPs to install sit next to this page and each link names its file
PAGE = """<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<title>Kodeck</title>
<h1>Kodeck</h1>
<p>Tapedeck for Kodi. Add this address as a source in Kodi's file manager and install the repository from a ZIP
file, then Kodeck from the Kodeck Repository. The add-on's own ZIP installs it without updates.</p>
<table>
<tr><td><a href="{repo}">{repo}</a></td></tr>
<tr><td><a href="{plugin}">{plugin}</a></td></tr>
</table>
</html>
"""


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
        for asset in ("icon.png", "fanart.jpg"):
            if (folder / asset).exists():
                shutil.copy2(folder / asset, out / asset)
        zips[addon_id] = target.relative_to(dist).as_posix()
    index = addons_xml(folders)
    (dist / "addons.xml").write_text(index, encoding="utf-8", newline="\n")
    (dist / "addons.xml.md5").write_text(hashlib.md5(index.encode("utf-8")).hexdigest(), encoding="ascii")
    (dist / ".nojekyll").write_text("")
    listed = {}
    for addon_id, path in zips.items():
        listed[addon_id] = Path(path).name
        shutil.copy2(dist / path, dist / listed[addon_id])
    page = PAGE.format(repo=listed["repository.kodeck"], plugin=listed["plugin.video.kodeck"])
    (dist / "index.html").write_text(page, encoding="utf-8", newline="\n")
    return zips


if __name__ == "__main__":
    for path in build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist").values():
        print(path)
