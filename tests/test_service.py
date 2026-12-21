import os
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import files, kodi, progress  # noqa: E402


class Housekeeping(unittest.TestCase):
    """What the service does once as Kodi starts."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()

    def test_addresses_with_the_token_leave_kodis_cache(self):
        wrapped = "image://https%3a%2f%2fdeck%2fapi%2fhistory%2f1%2fthumbnail%3fv%3d1%7cAuthorization%3dBearer%2520t%26"
        self.kodi.rpc_results["Textures.GetTextures"] = {"textures": [
            {"textureid": 3, "url": wrapped + "User-Agent%3dKodeck%252f0.3.23/"},
            {"textureid": 4, "url": wrapped + "User-Agent%3dAnother/"},  # another add-on's: not Kodeck's to remove
        ]}
        kodi.forget_addresses()
        self.assertEqual([r["params"] for r in self.kodi.rpc if r["method"] == "Textures.RemoveTexture"], [{"textureid": 3}])
        self.assertEqual(self.kodi.rpc[0]["params"]["filter"],
                         {"field": "url", "operator": "contains", "value": "Authorization=Bearer"})
        self.assertFalse(any("Bearer" in line for _, line in self.kodi.log))

    def test_what_was_left_behind_goes(self):
        folder = kodi.temp_dir()
        kept = os.path.join(folder, "pictures", "a.jpg")
        for path, age in ((os.path.join(folder, "7.vtt"), 2), (os.path.join(folder, "timeline-7-1.png"), 2),
                          (os.path.join(folder, "8.vtt"), 0), (kept, 2), (os.path.join(folder, "pictures", "b.jpg"), 40),
                          (os.path.join(folder, "pictures", "live", "c.jpg"), 2)):
            files.write(path, b"x")
            then = os.path.getmtime(path) - age * files.DAY
            os.utime(path, (then, then))
        progress.tidy()
        left = sorted(os.path.relpath(os.path.join(at, name), folder).replace(os.sep, "/")
                      for at, _, names in os.walk(folder) for name in names)
        self.assertEqual(left, ["8.vtt", "pictures/a.jpg"])


if __name__ == "__main__":
    unittest.main()
