"""Windows launcher for the clipper (no console window). Task Scheduler runs this file."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
# programs installed by winget land here; a scheduled task may not see the new PATH yet
links = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")
os.environ["PATH"] = links + os.pathsep + os.environ.get("PATH", "")
log = open(os.path.join(ROOT, "clipper.log"), "a", encoding="utf-8", buffering=1)
sys.stdout = sys.stderr = log

from tracker import clipper  # noqa: E402

clipper.load_env()
try:
    if len(sys.argv) > 1:
        clipper.clip(sys.argv[1])
    else:
        clipper.check()
except Exception:
    import traceback
    traceback.print_exc()
