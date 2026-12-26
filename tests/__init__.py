import atexit
import os
import shutil
import socketserver
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin.video.kodeck", "resources", "lib"))

# what the tests write is in one folder, which goes as they end: a run left hundreds behind
tempfile.tempdir = tempfile.mkdtemp(prefix="kodeck-tests-")
atexit.register(shutil.rmtree, tempfile.tempdir, ignore_errors=True)

# a server ends when it next looks whether it is to: hundreds of them, half a second each, took a quarter of the time
socketserver.BaseServer.serve_forever.__defaults__ = (0.02,)
